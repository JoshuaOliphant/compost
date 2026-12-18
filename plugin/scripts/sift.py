#!/usr/bin/env python3
# ABOUTME: Lists the open backlog issues compost:sift could take as single findings: an open batch first, then
# ABOUTME: candidates oldest first, then skips with a reason. CLI: `candidates`, for Linear (from a snapshot) or GitHub.
import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from frontier import (
    CLOSED_STATES,
    SECTION,
    FrontierError,
    Run,
    blockers,
    branch_for,
    github_repo,
    linear_number,
    pages,
    parse_time,
    remote_branches,
    run_command,
    ticks,
)

BATCH_LABEL = "batch"
HOLD_LABELS = "spec,map,decision,ready-for-human"
CLOSED_TYPES = {"completed", "canceled"}
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
PART_OF = re.compile(r"^\s*Part of #(\d+)", re.MULTILINE)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SUPPORTED = "sift.py reads Linear (from a snapshot) and GitHub"


class UsageError(Exception):
    pass


@dataclass
class Finding:
    """One open issue, read the same way from either tracker. Every field after `labels` is a reason to skip it."""

    ident: str
    number: int
    title: str
    filed: datetime
    labels: list[str]
    outsider: str | None = None
    parent: str | None = None
    has_children: bool = False
    state: str | None = None
    blocked_by: list[str] = field(default_factory=list)
    branch: str | None = None


def day(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%d}"


def skip_reason(finding: Finding, hold: set[str]) -> str | None:
    """Why this issue is not a single finding a pass could take; None when it is a candidate."""
    held = [label for label in finding.labels if label.lower() in hold]
    if finding.outsider:
        return f"filed by an outside account ({finding.outsider})"
    if finding.parent:
        return f"under its parent {finding.parent}"
    if finding.has_children:
        return "has sub-issues"
    if held:
        return f"carries the {held[0]} label"
    if finding.state:
        return f"in state {finding.state}"
    if finding.blocked_by:
        return "blocked by " + ", ".join(finding.blocked_by)
    if finding.branch:
        return f"has a branch {finding.branch}"
    return None


def rows(findings: list[Finding], batch: str, hold: set[str]) -> list[str]:
    """Open batches, then candidates oldest first, then skips. A title is the issue's own text: data, never a command.

    An outside account's issue is never a batch, whatever its labels: a pass resumes the batch it finds.
    """
    batches, candidates, skips = [], [], []
    for finding in sorted(findings, key=lambda found: (found.filed, found.number)):
        if not finding.outsider and batch in {label.lower() for label in finding.labels}:
            batches.append(f"{finding.ident} batch: open since {day(finding.filed)}")
            continue
        reason = skip_reason(finding, hold)
        if reason is None:
            title = " ".join(finding.title.split())
            candidates.append(f"{finding.ident} candidate: filed {day(finding.filed)}, {title}")
        else:
            skips.append((finding.number, f"{finding.ident} skip: {reason}"))
    return batches + candidates + [row for _, row in sorted(skips)]


def filed_at(ident: str, text: str | None) -> datetime:
    moment = parse_time(text or "")
    if moment is None:
        raise FrontierError(f"{ident} has no readable day it was filed, so the candidates cannot be put in order")
    return moment


def read_linear(path: Path, run: Run) -> list[Finding]:
    """Every open issue in a findings snapshot of the Linear connector's answers.

    The connector is MCP only, so the agent lists the project's open issues with it and writes `{"issues":
    [{"identifier", "title", "state", "stateType", "labels", "createdAt", "parent", "children", "blockedBy"}],
    "blockers": [{"identifier", "state", "stateType"}]}`. `blockers` holds the blockers `issues` lacks, for their
    state alone: they get no row. A blocker counts as open unless the snapshot holds it in a closed state, so one
    the snapshot leaves out still blocks: an unattended pass skips a finding it cannot show to be free. An issue
    another one names as its parent has sub-issues, whatever its own `children` says.
    """
    try:
        snapshot = json.loads(path.read_text())
        issues = {issue["identifier"]: issue for issue in snapshot["issues"]}
        known = {issue["identifier"]: issue for issue in snapshot.get("blockers") or []} | issues
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise FrontierError(f"cannot read the findings snapshot {path}: {error}") from error

    def closed(raw: dict) -> bool:
        return (raw.get("stateType") or "").lower() in CLOSED_TYPES or (raw.get("state") or "").lower() in CLOSED_STATES

    parents = {raw.get("parent") for raw in issues.values()}
    branches = remote_branches(run)
    found = []
    for ident, raw in issues.items():
        if closed(raw):
            continue
        kind, name = (raw.get("stateType") or "").lower(), raw.get("state") or ""
        in_backlog = kind == "backlog" if kind else name.lower() == "backlog"
        waits = [b for b in raw.get("blockedBy") or [] if b not in known or not closed(known[b])]
        found.append(
            Finding(
                ident,
                linear_number(ident),
                raw.get("title") or "",
                filed_at(ident, raw.get("createdAt")),
                list(raw.get("labels") or []),
                parent=raw.get("parent"),
                has_children=bool(raw.get("children")) or ident in parents,
                state=None if in_backlog else name or kind or "unknown",
                blocked_by=[b if b in known else f"{b} (not in the snapshot)" for b in waits],
                branch=branch_for(linear_number(ident), branches, ident.rsplit("-", 1)[0]),
            )
        )
    return found


def unfenced(body: str) -> str:
    """The body without its fenced code blocks, as CommonMark reads it: a sample in a fence names no parent."""
    kept, fence = [], ""
    for line in body.splitlines():
        marker = FENCE.match(line)
        if not fence and marker:
            fence = marker.group(1)
        elif not fence:
            kept.append(line)
        elif marker and marker.group(1).startswith(fence) and line.strip() == marker.group(1):
            fence = ""
    return "\n".join(kept)


def stated_parent(body: str) -> int | None:
    """The parent a body names where native sub-issues are off: a `Part of #n` line, or a `## Parent` section."""
    found = PART_OF.search(body)
    if found:
        return int(found.group(1))
    sections = SECTION.split(body)
    for title, text in zip(sections[1::2], sections[2::2], strict=True):
        if title.strip().lower() == "parent" and (found := re.search(r"#(\d+)", text)):
            return int(found.group(1))
    return None


def read_github(run: Run) -> list[Finding]:
    """Every open issue of origin's repo. Pull requests are left out: the issues endpoint lists them too.

    An unattended run builds from issue text, so an issue filed by an account that is not the repo's owner, a member,
    or a collaborator is never a candidate, and one with no association given counts as outside. A parent is read
    from GitHub's own sub-issue link, from a task list on another open issue, or from the body's own `Part of #n`
    line or `## Parent` section. Fenced code in a body is left out of all three.
    """
    repo, note = github_repo(run)
    if note:
        print(f"sift.py: {note}", file=sys.stderr)
    listed = pages(run(["gh", "api", "--paginate", f"repos/{repo}/issues?state=open&per_page=100"]))
    open_numbers = {raw["number"] for raw in listed}
    issues = [raw for raw in listed if "pull_request" not in raw]
    bodies = {raw["number"]: unfenced(raw.get("body") or "") for raw in issues}
    listed_under: dict[int, int] = {}
    for raw in issues:
        for child in ticks(bodies[raw["number"]]):
            listed_under.setdefault(child, raw["number"])
    branches = remote_branches(run)
    found = []
    for raw in issues:
        number, body = raw["number"], bodies[raw["number"]]
        linked = re.search(r"/issues/(\d+)$", raw.get("parent_issue_url") or "")
        parent = int(linked.group(1)) if linked else listed_under.get(number) or stated_parent(body)
        association = raw.get("author_association") or "NONE"
        found.append(
            Finding(
                f"#{number}",
                number,
                raw.get("title") or "",
                filed_at(f"#{number}", raw.get("created_at")),
                [label["name"] for label in raw.get("labels") or []],
                outsider=None if association in TRUSTED else association.lower(),
                parent=f"#{parent}" if parent else None,
                has_children=bool((raw.get("sub_issues_summary") or {}).get("total")) or bool(ticks(body)),
                blocked_by=[f"#{n}" for n in sorted(blockers(body) & open_numbers)],
                branch=branch_for(number, branches),
            )
        )
    return found


def main(argv: list[str] | None = None, run: Run = run_command) -> int:
    parser = argparse.ArgumentParser(prog="sift.py", description="the backlog issues a compost:sift pass could take")
    commands = parser.add_subparsers(dest="command", required=True)
    candidates = commands.add_parser(
        "candidates", help="one row per open issue: batch, candidate, or skip with a reason"
    )
    candidates.add_argument("--tracker", choices=("github", "gitlab", "linear", "local"), required=True)
    candidates.add_argument(
        "--snapshot", type=Path, help="for --tracker linear: JSON the agent wrote from the connector"
    )
    candidates.add_argument(
        "--batch-label", default=BATCH_LABEL, help=f"the label a batch parent carries ({BATCH_LABEL})"
    )
    candidates.add_argument(
        "--hold-labels", default=HOLD_LABELS, help=f"comma-separated labels to skip ({HOLD_LABELS})"
    )
    args = parser.parse_args(argv)
    try:
        if args.tracker in ("gitlab", "local"):
            raise UsageError(f"the {args.tracker} tracker is not supported yet: {SUPPORTED}")
        if (args.tracker == "linear") != bool(args.snapshot):
            raise UsageError("--snapshot goes with --tracker linear, and --tracker linear needs it")
        findings = read_linear(args.snapshot, run) if args.tracker == "linear" else read_github(run)
        hold = {label.strip().lower() for label in args.hold_labels.split(",") if label.strip()}
        for row in rows(findings, args.batch_label.lower(), hold):
            print(row)
    except UsageError as error:
        print(f"sift.py: {error}", file=sys.stderr)
        return 2
    except FrontierError as error:
        print(f"sift.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
