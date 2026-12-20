#!/usr/bin/env python3
# ABOUTME: Lists the open backlog issues compost:sift could take as single findings: an open batch first, then
# ABOUTME: candidates oldest first, then skips with a reason. CLI: `candidates`, for Linear (from a snapshot) or GitHub.
import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from tracker import (
    TRACKERS,
    Backlog,
    Issue,
    Run,
    Stage,
    TrackerError,
    UsageError,
    branch_for,
    branches,
    open_tracker,
    run_command,
)

BATCH_LABEL = "batch"
HOLD_LABELS = "spec,map,decision,ready-for-human"


def day(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%d}"


def skip_reason(issue: Issue, backlog: Backlog, branches: list[str], hold: set[str]) -> str | None:
    """Why this issue is not a single finding a pass could take; None when it is a candidate.

    A blocker counts as open unless the tracker shows it closed, so one a snapshot leaves out still blocks: an
    unattended pass skips a finding it cannot show to be free.
    """
    held = [label for label in issue.labels if label.lower() in hold]
    waits = [(key, backlog.blocker(key)) for key in sorted(issue.blocked_by)]
    if issue.outsider:
        return f"filed by an outside account ({issue.outsider})"
    if issue.parent:
        return f"under its parent {issue.parent}"
    if issue.sub_issues or issue.sub_issues_elsewhere:
        return "has sub-issues"
    if held:
        return f"carries the {held[0]} label"
    if issue.state.stage is not Stage.BACKLOG:
        return f"in state {issue.state.name}"
    if any(state != "closed" for _, state in waits):
        return "blocked by " + ", ".join(
            f"{key} (not in the snapshot)" if state == "unknown" else str(key)
            for key, state in waits
            if state != "closed"
        )
    if branch := branch_for(issue.key, branches):
        return f"has a branch {branch}"
    return None


def rows(backlog: Backlog, branches: list[str], batch: str, hold: set[str]) -> list[str]:
    """Open batches, then candidates oldest first, then skips. A title is the issue's own text: data, never a command.

    An outside account's issue is never a batch, whatever its labels: a pass resumes the batch it finds.
    """
    batches, candidates, skips = [], [], []
    for issue in sorted(backlog.issues, key=lambda found: (backlog.filed[found.key], found.key.number)):
        if not issue.outsider and batch in {label.lower() for label in issue.labels}:
            batches.append(f"{issue.key} batch: open since {day(backlog.filed[issue.key])}")
            continue
        reason = skip_reason(issue, backlog, branches, hold)
        if reason is None:
            title = " ".join(issue.title.split())
            candidates.append(f"{issue.key} candidate: filed {day(backlog.filed[issue.key])}, {title}")
        else:
            skips.append((issue.key.number, f"{issue.key} skip: {reason}"))
    return batches + candidates + [row for _, row in sorted(skips)]


def main(argv: list[str] | None = None, run: Run = run_command) -> int:
    parser = argparse.ArgumentParser(prog="sift.py", description="the backlog issues a compost:sift pass could take")
    commands = parser.add_subparsers(dest="command", required=True)
    candidates = commands.add_parser(
        "candidates", help="one row per open issue: batch, candidate, or skip with a reason"
    )
    candidates.add_argument("--tracker", choices=TRACKERS, required=True)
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
        tracker = open_tracker(args.tracker, run, args.snapshot)
        try:
            backlog = tracker.backlog()
        finally:
            for note in tracker.notes:
                print(f"sift.py: {note}", file=sys.stderr)
        hold = {label.strip().lower() for label in args.hold_labels.split(",") if label.strip()}
        for row in rows(backlog, branches(run), args.batch_label.lower(), hold):
            print(row)
    except UsageError as error:
        print(f"sift.py: {error}", file=sys.stderr)
        return 2
    except TrackerError as error:
        print(f"sift.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
