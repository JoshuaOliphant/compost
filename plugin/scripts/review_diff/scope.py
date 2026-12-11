#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Prints the git facts a review-changes scope needs as JSON: resolved SHAs, repo, dirty, shortstat, commits,
# ABOUTME: changed files and the new-side line ranges of every hunk, so no model hand-converts hunk headers.
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


class GitError(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def repo_name(repo: Path) -> str:
    try:
        url = git(repo, "remote", "get-url", "origin").strip()
    except GitError:
        return Path(git(repo, "rev-parse", "--show-toplevel").strip()).name
    path = re.sub(r"^[a-z+]+://[^/]+/|^[^@/]+@[^:]+:", "", url)
    return path.removesuffix(".git").strip("/")


def changed_ranges(diff: str) -> list[dict]:
    """New-side ranges per file from `git diff -U0`: [c, c+d-1], d left out meaning 1; a pure deletion gives [c, c+1]."""
    changed: list[dict] = []
    old = ""
    for line in diff.splitlines():
        if line.startswith("--- "):
            old = line[6:].rstrip("\t") if line.startswith("--- a/") else ""
        elif line.startswith("+++ "):
            changed.append({"file": line[6:].rstrip("\t") if line.startswith("+++ b/") else old, "lines": []})
        elif match := HUNK.match(line):
            start, count = int(match[1]), 1 if match[2] is None else int(match[2])
            changed[-1]["lines"].append([start, start + 1] if count == 0 else [start, start + count - 1])
    return changed


def facts(repo: Path, base: str, head: str) -> dict:
    base_sha = git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").strip()
    head_sha = git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").strip()
    three_dot = f"{base_sha}...{head_sha}"
    files = git(repo, "diff", "--name-only", three_dot).splitlines()
    status = git(repo, "status", "--porcelain", "--", *files).strip() if files else ""
    return {
        "base": base_sha,
        "head": head_sha,
        "repo": repo_name(repo),
        "dirty": bool(status),
        "diffCommand": f"git diff {three_dot}",
        "shortstat": git(repo, "diff", "--shortstat", three_dot).strip(),
        "commits": git(repo, "log", "--oneline", f"{base_sha}..{head_sha}").splitlines(),
        "files": files,
        "changed": changed_ranges(git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", three_dot)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scope.py", description=__doc__)
    parser.add_argument("--base", required=True, help="the fixed point: a ref or SHA")
    parser.add_argument("--head", default="HEAD", help="the head under review")
    parser.add_argument("--dir", default=".", help="the checkout under review")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(facts(Path(args.dir), args.base, args.head), indent=2))
    except GitError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
