#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Records what one round of compost:review read and found, in a git note under refs/notes/compost-review on the
# ABOUTME: commit the round ended on. ready.py puts a branch's rounds in its pull request's proof.
"""CLI, run in the repo's checkout, on the commit the round ended on (its fixes included):

  review_record.py write --json '<record>' [--rev HEAD] [--rewritten]
  review_record.py show <rev>          its rounds, one line of JSON each, or none

The record is one JSON object:

  base, head   the round read what head has and base lacks; for an issue landed by a merge, <merge>^1 and <merge>^2
  round        its number
  path         "workflow" or "by hand"
  axes         {"Standards": s, "Spec": s}, each "completed" or "failed: <why>"; Spec may be "skipped: no spec found"
  built_in     "ran", or why the built-in code review didn't
  findings     [{"id", "severity": blocker|major|minor, "outcome": fixed|refuted|parked|open, "commits": [its fixes]}]
  comment      the link to the round's comment, or "in session" when no issue or open pull request could hold it

Rounds add up: a branch is reviewed when they read all of it between them. To change a finding's outcome later, record
its round again, with the same base, head, round and comment and only that finding. --rewritten is for a round whose
base or head an amend or a rebase took off the branch: give both SHAs in full.

Exit codes: 0 done, 2 refused, with nothing written."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import git_notes
import review_log
from git_notes import GitError, built_on, commit_of, git_lines
from ready_rule import ProofError, Round, read_round


def full(repo: Path, data: dict, rewritten: bool) -> dict:
    """`data` with each commit it names spelled out, so a short SHA from a comment is taken too. This clone may not have
    the ends of a rewritten round."""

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
    ends = data if rewritten else spelled(spelled(data, "base"), "head")
    return ends | {"findings": findings}


def record(repo: Path, rev: str, data: dict, rewritten: bool) -> Round:
    now = read_round(full(repo, data, rewritten) | {"time": datetime.now(timezone.utc).isoformat()})
    ended = commit_of(repo, rev)
    if not rewritten and not built_on(repo, now.base, ended):
        raise ProofError(
            f"base {now.base[:7]} is not in {ended[:7]}'s history; for a whole branch it is the merge-base"
        )
    if not rewritten and not git_lines(repo, "rev-list", "--max-count=1", f"{now.base}..{now.head}"):
        raise ProofError("the round read nothing: head has no commit that base lacks")
    named = [*([] if rewritten else [now.head]), *(sha for finding in now.findings for sha in finding.commits)]
    if missing := [sha for sha in named if not built_on(repo, sha, ended)]:
        raise ProofError(
            f"{missing[0][:7]} is not in {ended[:7]}'s history; record the round on the commit it ended on"
        )
    review_log.add(repo, ended, asdict(now))
    return now


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    writing = commands.add_parser("write")
    writing.add_argument("--rev", default="HEAD")
    writing.add_argument("--rewritten", action="store_true")
    writing.add_argument("--json", required=True, dest="data")
    commands.add_parser("show").add_argument("rev")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        if args.command == "show":
            print("\n".join(map(json.dumps, review_log.read(repo, args.rev))) or "none")
            return 0
        data = git_notes.json_object(args.data)
        if data is None:
            raise ProofError("--json takes one JSON object")
        found = record(repo, args.rev, data, args.rewritten)
    except (GitError, ProofError) as error:
        print(f"review_record.py: {error}", file=sys.stderr)
        return 2
    print(f"Recorded round {found.round}, which read {found.base[:7]}..{found.head[:7]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
