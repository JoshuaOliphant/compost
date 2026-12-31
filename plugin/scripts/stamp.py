#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
# ABOUTME: The verify stamp: one line of JSON kept as a git note under refs/notes/compost-verify on the verified commit.
# ABOUTME: `write` stamps a commit with compost:verify's summary, `show <rev>` prints it or `none`, `log <range>` lists both.
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import git_notes
from git_notes import VERIFY, GitError

NONE = "none"


def read(repo: Path, rev: str) -> str | None:
    """The stamp on `rev`, or None when it has none or git copied it there from the commit it names."""
    stamped = git_notes.read(repo, VERIFY, rev)
    sha = git_notes.commit_of(repo, rev)
    return stamped if (git_notes.json_object(stamped or "") or {}).get("commit", sha) == sha else None


def log(repo: Path, revisions: str) -> list[tuple[str, str | None]]:
    """Every commit `git rev-list <revisions>` names, newest first, with its stamp or None."""
    return [(sha, read(repo, sha)) for sha in git_notes.git_lines(repo, "rev-list", revisions)]


def main(argv: list[str] | None = None, out=sys.stdout) -> int:
    parser = argparse.ArgumentParser(prog="stamp.py")
    commands = parser.add_subparsers(dest="command", required=True)
    writing = commands.add_parser("write", help="stamp a commit with a verify summary")
    writing.add_argument("--rev", default="HEAD")
    writing.add_argument("--json", required=True, dest="summary", help="the summary, one JSON object")
    commands.add_parser("show", help="print a commit's stamp, or none").add_argument("rev")
    commands.add_parser("log", help="list each commit in a range with its stamp, or none").add_argument("revisions")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        if args.command == "write":
            summary = git_notes.json_object(args.summary)
            if summary is None:
                print("stamp.py: --json takes one JSON object", file=sys.stderr)
                return 2
            sha = git_notes.commit_of(repo, args.rev)
            git_notes.write(repo, VERIFY, sha, {**summary, "commit": sha})
        elif args.command == "show":
            print(read(repo, args.rev) or NONE, file=out)
        else:
            for sha, stamped in log(repo, args.revisions):
                print(f"{sha[:12]} {stamped or NONE}", file=out)
    except GitError as error:
        print(f"stamp.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
