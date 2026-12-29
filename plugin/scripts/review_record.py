#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: The review's record: what one round of compost:review covered and found, kept as a git note under
# ABOUTME: refs/notes/compost-review on the commit the round ended on. ready.py turns it into a pull request's proof.
"""CLI, run in the repo's checkout, on the commit the round ended on (its fixes included):

  review_record.py write --json '<record>' [--rev HEAD]
  review_record.py show <rev>

The record is one JSON object:

  base, head   the commits the round reviewed from and to; a later round's base is the head of the round before it, and
               its record then carries that round's base and findings on
  round        its number
  path         "workflow" or "by hand"
  axes         {"Standards": s, "Spec": s}, each "completed", "skipped: <why>" or "failed: <why>"
  built_in     "ran", or why the built-in code review didn't
  findings     [{"id", "severity": blocker|major|minor, "outcome": fixed|refuted|parked|open, "commits": [its fixes]}]
  comment      the link to the round's comment

Exit codes: 0 done, 2 refused, with nothing written."""

from __future__ import annotations

import argparse
import sys
from dataclasses import asdict, replace
from pathlib import Path

import git_notes
from git_notes import REVIEW, GitError, built_on, commit_of
from ready_rule import ProofError, Review, read_review
from review_log import rounds


def full(repo: Path, data: dict) -> dict:
    """`data` with each commit it names spelled out, so a short SHA from a comment is taken too."""

    def spelled(holder: dict, name: str) -> dict:
        return holder | {name: commit_of(repo, holder[name])} if isinstance(holder.get(name), str) else holder

    findings = data.get("findings", [])
    if isinstance(findings, list) and all(isinstance(one, dict) for one in findings):
        findings = [
            one | {"commits": [commit_of(repo, str(sha)) for sha in one["commits"]]}
            if isinstance(one.get("commits"), list)
            else one
            for one in findings
        ]
    return spelled(spelled(data, "base"), "head") | {"findings": findings}


def carried(before: Review | None, now: Review) -> Review:
    """`now` with the rounds before it, when it began where the last one ended: their base, and each finding it doesn't
    name again."""
    if before is None:
        return now
    named = {finding.id for finding in now.findings}
    kept = tuple(finding for finding in before.findings if finding.id not in named)
    return replace(now, base=before.base, findings=kept + now.findings)


def record(repo: Path, rev: str, data: dict) -> Review:
    now = read_review(full(repo, data))
    ended = commit_of(repo, rev)
    if not built_on(repo, now.base, now.head):
        raise ProofError("base must come before head")
    named = [now.head, *(sha for finding in now.findings for sha in finding.commits)]
    if missing := [sha for sha in named if not built_on(repo, sha, ended)]:
        raise ProofError(
            f"{missing[0][:7]} is not in {ended[:7]}'s history; record the round on the commit it ended on"
        )
    before = next((one for one in rounds(repo, ended, now.base) if one.head == now.base), None)
    found = carried(before, now)
    git_notes.write(repo, REVIEW, ended, asdict(found))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    writing = commands.add_parser("write")
    writing.add_argument("--rev", default="HEAD")
    writing.add_argument("--json", required=True, dest="data")
    commands.add_parser("show").add_argument("rev")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        if args.command == "show":
            print(git_notes.read(repo, REVIEW, args.rev) or "none")
            return 0
        data = git_notes.json_object(args.data)
        if data is None:
            raise ProofError("--json takes one JSON object")
        found = record(repo, args.rev, data)
    except (GitError, ProofError) as error:
        print(f"review_record.py: {error}", file=sys.stderr)
        return 2
    print(f"Recorded round {found.round}, which covers {found.base[:7]}..{found.head[:7]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
