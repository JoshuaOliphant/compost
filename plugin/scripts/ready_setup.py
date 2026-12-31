#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: compost:setup's offer of the ready check: what it would add to a GitHub repo and what it would cost in Actions
# ABOUTME: minutes, and the user's answer applied to the workflow file, the instructions file and testing.md.
"""CLI, run in the repo's checkout:

  ready_setup.py report          what is settled, or what setup would offer; changes nothing
  ready_setup.py answer yes|no   turn the check on, or move it to compost's newest commit, or keep it off

Exit codes: 0 done, 2 an error, with nothing changed."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_record
from casetools.at_commit import FULL_SHA
from ready_rule import CONTEXT
from tracker import TrackerError, remotes_of, repo_of, run_command

Run = Callable[[list[str]], str]
LIMIT, ON, DECLINED = "Ready check", "on", "declined"
WORKFLOW = Path(".github/workflows/compost-ready.yml")
TEMPLATE = Path(__file__).resolve().parents[1] / "skills" / "setup" / "references" / "ready-workflow.yml"
COMPOST = "https://github.com/JoshuaOliphant/compost"
PIN = re.compile(rf'COMPOST: "({FULL_SHA.pattern})"')
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md", ".claude/AGENTS.md")
SKILLS_BLOCK = "## Agent skills"
LINE = (
    f"A pull request is ready only when its `{CONTEXT}` status passes, and `compost:finish` gets it there. A session "
    "without compost leaves the pull request a draft and says what is missing: verify, review, or both."
)
ENTRY = f"\n### {LIMIT}\n\n{LINE}\n"
DAYS = 30
# A job is billed a whole minute. Besides one run a push, a pull request gets about this many: opened, its text edited
# with the proof, and marked ready.
RUNS_BESIDES_PUSHES = 3


class SetupError(Exception):
    pass


def newest(run: Run) -> str:
    """compost's newest commit on its main branch."""
    found = re.match(rf"{FULL_SHA.pattern}\t", run(["git", "ls-remote", COMPOST, "refs/heads/main"]))
    if not found:
        raise SetupError(f"could not read the newest commit of {COMPOST}")
    return found.group().strip()


def pinned(repo: Path) -> str | None:
    path = repo / WORKFLOW
    found = PIN.search(path.read_text()) if path.is_file() else None
    return found.group(1) if found else None


def minutes(name: str, run: Run, now: datetime) -> str:
    """What the check would have cost in the last 30 days, from the repo's own pull requests."""
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # GitHub lists 100 at most, which is enough for an estimate.
    listed = run(["gh", "api", f"repos/{name}/pulls?state=all&sort=created&direction=desc&per_page=100"])
    numbers = [pull["number"] for pull in json.loads(listed) if pull["created_at"] >= since]
    pushes = sum(json.loads(run(["gh", "api", f"repos/{name}/pulls/{number}"]))["commits"] for number in numbers)
    total = pushes + RUNS_BESIDES_PUSHES * len(numbers)
    more = "at least " if len(numbers) == 100 else ""
    return (
        f"The repo is private, so it uses Actions minutes: {more}about {total} a month, going by the {len(numbers)} "
        f"pull requests opened in the last {DAYS} days."
    )


def report(repo: Path, run: Run, now: datetime) -> str:
    answer = gate_record.limit((repo / gate_record.TESTING_DOC).read_text(), LIMIT)
    if answer == ON:
        latest, held = newest(run), pinned(repo)
        runs = f"It runs compost at {held[:7]}" if held else f"{WORKFLOW} is gone or names no commit"
        return f"{LIMIT}: on, settled. {runs}{', the newest.' if held == latest else f'; `answer yes` puts it at {latest[:7]}.'}"
    if answer:
        return f"{LIMIT}: {answer}, settled."
    origin = remotes_of(run).get("origin", "")
    name = repo_of(origin)
    if not name or "github.com" not in origin:
        return f"{LIMIT}: not offered. It needs a repo on GitHub."
    private = json.loads(run(["gh", "api", f"repos/{name}"]))["private"]
    cost = minutes(name, run, now) if private else "The repo is public, so it costs no Actions minutes."
    return (
        f"{LIMIT}: off. It would add {WORKFLOW} and one line to the instructions file. Each pull request then shows a "
        f"`{CONTEXT}` status: whether compost's verify and review covered its latest commit. It blocks nothing. {cost}"
    )


def instructions(repo: Path) -> Path:
    for name in INSTRUCTIONS:
        path = repo / name
        if path.is_file() and SKILLS_BLOCK in headings(path.read_text()):
            return path
    raise SetupError(f"no instructions file here has a `{SKILLS_BLOCK}` block; write that first")


def headings(text: str) -> list[str]:
    """Each line of `text` that starts a section, and "" for every other one, those in a code fence included."""
    return [line.rstrip() if prose and line.startswith("## ") else "" for line, prose in gate_record.prose_lines(text)]


def with_line(text: str) -> str:
    """`text` with the check's entry last in its Agent skills block."""
    lines, starts = text.splitlines(keepends=True), headings(text)
    block = starts.index(SKILLS_BLOCK)
    end = next((at for at in range(block + 1, len(lines)) if starts[at]), len(lines))
    held, rest = "".join(lines[:end]).rstrip("\n"), "".join(lines[end:])
    return f"{held}\n{ENTRY}{chr(10) if rest else ''}{rest}"


def apply(repo: Path, yes: bool, run: Run) -> str:
    doc = repo / gate_record.TESTING_DOC
    recorded, workflow = doc.read_text(), repo / WORKFLOW
    if yes:
        commit, told = newest(run), instructions(repo)
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(TEMPLATE.read_text().replace("<commit>", commit))
        if ENTRY not in told.read_text():
            told.write_text(with_line(told.read_text()))
        doc.write_text(gate_record.set_limit(recorded, LIMIT, ON))
        written = f"{WORKFLOW}, {told.relative_to(repo)} and {gate_record.TESTING_DOC}"
        return f"{LIMIT}: on, running compost at {commit[:7]}. Commit {written}."
    if pinned(repo):
        workflow.unlink()
    for path in filter(Path.is_file, (repo / name for name in INSTRUCTIONS)):
        if ENTRY in (text := path.read_text()):
            path.write_text(text.replace(ENTRY, ""))
    doc.write_text(gate_record.set_limit(recorded, LIMIT, DECLINED))
    return f"{LIMIT}: declined."


def main(argv: list[str] | None = None, run: Run = run_command, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("report")
    commands.add_parser("answer").add_argument("yes", choices=("yes", "no"))
    args = parser.parse_args(argv)
    try:
        repo = Path(run(["git", "rev-parse", "--show-toplevel"]).strip())
        if args.command == "report":
            print(report(repo, run, now or datetime.now(timezone.utc)))
        else:
            print(apply(repo, args.yes == "yes", run))
    except (SetupError, TrackerError, OSError) as error:
        print(f"ready_setup.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
