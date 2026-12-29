#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Records what one round of compost:review read and found, in a git note under refs/notes/compost-review on the
# ABOUTME: commit the round ended on. ready.py joins a branch's rounds into its pull request's proof.
"""CLI, run in the repo's checkout, on the commit the round ended on (its fixes included):

  review_record.py write --json '<record>' [--rev HEAD] [--target origin/main]
  review_record.py show <rev>          its rounds, one line of JSON each, or none

The record is one JSON object:

  base, head   the commits the round read from and to
  round        its number
  path         "workflow" or "by hand"
  axes         {"Standards": s, "Spec": s}, each "completed", "skipped: <why>" or "failed: <why>"
  built_in     "ran", or why the built-in code review didn't
  findings     [{"id", "severity": blocker|major|minor, "outcome": fixed|refuted|parked|open, "commits": [its fixes]}]
  comment      the link to the round's comment

Rounds add up: a branch is reviewed when they read all of it between them, and a finding's id is its own on the branch.
To change a finding's outcome later, record the same round again with only that finding.

Exit codes: 0 done, 2 refused, with nothing written."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import git_notes
import review_log
from git_notes import GitError, built_on, commit_of, git, git_lines
from ready_rule import ProofError, Review, read_review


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


def ids_of_other_rounds(repo: Path, ended: str, target: str, now: Review) -> set[str]:
    since = [f"^{target}"] if git(repo, "rev-parse", "--verify", "--quiet", target).returncode == 0 else []
    held = review_log.rounds(repo, git_lines(repo, "rev-list", ended, *since))
    return {one.id for other in held if (other.base, other.head) != (now.base, now.head) for one in other.findings}


def record(repo: Path, rev: str, target: str, data: dict) -> Review:
    now = read_review(full(repo, data))
    ended = commit_of(repo, rev)
    if not built_on(repo, now.base, now.head):
        raise ProofError("base must come before head")
    named = [now.head, *(sha for finding in now.findings for sha in finding.commits)]
    if missing := [sha for sha in named if not built_on(repo, sha, ended)]:
        raise ProofError(
            f"{missing[0][:7]} is not in {ended[:7]}'s history; record the round on the commit it ended on"
        )
    if used := sorted({one.id for one in now.findings} & ids_of_other_rounds(repo, ended, target, now)):
        raise ProofError(f"another round has a finding {used[0]}; give this one an id of its own")
    review_log.add(repo, ended, asdict(now))
    return now


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    writing = commands.add_parser("write")
    writing.add_argument("--rev", default="HEAD")
    writing.add_argument("--target", default="origin/main")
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
        found = record(repo, args.rev, args.target, data)
    except (GitError, ProofError) as error:
        print(f"review_record.py: {error}", file=sys.stderr)
        return 2
    print(f"Recorded round {found.round}, which read {found.base[:7]}..{found.head[:7]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
