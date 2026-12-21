#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Prints the git facts a review-changes scope needs as JSON: resolved SHAs, repo, dirty, shortstat, commits, changed
# ABOUTME: files, hunk ranges for the branch and since a re-review's last round, and the review guide in force at the base.
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^ {0,3}##[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
TITLE = re.compile(r"^ {0,3}#(?:[ \t]|$)")
GUIDE_SECTIONS = {
    "failure": "failure",
    "minor cap": "minorCap",
    "skip": "skip",
    "evidence": "evidence",
    "checks": "checks",
}
STARTER = Path(__file__).resolve().parents[2] / "skills" / "setup" / "references" / "review-md.md"


class GitError(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotePath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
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
    header = True  # `---`/`+++` are file headers only between a `diff --git` line and its first hunk
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            header = True
        elif header and line.startswith("--- "):
            old = line[6:].rstrip("\t") if line.startswith("--- a/") else ""
        elif header and line.startswith("+++ "):
            changed.append({"file": line[6:].rstrip("\t") if line.startswith("+++ b/") else old, "lines": []})
        elif match := HUNK.match(line):
            header = False
            start, count = int(match[1]), 1 if match[2] is None else int(match[2])
            changed[-1]["lines"].append([start, start + 1] if count == 0 else [start, start + count - 1])
    return changed


def sections(markdown: str) -> dict[str, str]:
    """Each `## ` heading's body, stripped, keyed by the heading in lower case without closing `#`s. As in CommonMark,
    a heading may be indented up to three spaces, a `# ` heading ends the section before it, and a heading inside a
    fenced block is body text: a fence opens with three or more backticks or tildes (not a backtick run with another
    backtick after it, which is inline code) and closes only with a run of the same character at least as long with
    nothing after it."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    fence = ""
    for line in markdown.splitlines():
        if run := FENCE.match(line):
            marker, rest = run[1], run[2]
            if fence and marker[0] == fence[0] and len(marker) >= len(fence) and not rest.strip():
                fence = ""
            elif not fence and not (marker[0] == "`" and "`" in rest):
                fence = marker
        elif not fence and (heading := HEADING.match(line)):
            current = found.setdefault(heading[1].lower(), [])
            continue
        elif not fence and TITLE.match(line):
            current = None
            continue
        if current is not None:
            current.append(line)
    return {heading: "\n".join(body).strip() for heading, body in found.items()}


def starter_guide() -> dict[str, str]:
    """The sections of the first fenced block in the REVIEW.md starter compost:setup offers."""
    block = STARTER.read_text().split("```markdown\n", 1)[1].split("\n```", 1)[0]
    return sections(block)


def guide(repo: Path, base_sha: str) -> dict:
    """The review guide in force: the base's root REVIEW.md, each section it leaves out taken from the starter."""
    defaults = starter_guide()
    stated, source = {}, "defaults"
    if git(repo, "ls-tree", "--name-only", base_sha, "--", "REVIEW.md").strip():
        # The base has one: a read that fails (an unfetched blob) stops the scope rather than review without it.
        stated, source = sections(git(repo, "show", f"{base_sha}:REVIEW.md")), "REVIEW.md"
    merged = {**defaults, **stated}
    result: dict = {"source": source}
    for heading, field in GUIDE_SECTIONS.items():
        result[field] = merged.get(heading, "")
    cap = result["minorCap"]
    default_cap = int(defaults["minor cap"])
    if re.fullmatch(r"\d+", cap):
        result["minorCap"] = int(cap)
    else:
        result["minorCap"] = default_cap
        result["problem"] = f"Minor cap {cap!r} is not a whole number; using {default_cap}"
    return result


def delta(repo: Path, since: str, head_sha: str, files: list[str]) -> dict:
    """The new-side ranges changed since a re-review's last round, or why they can't be trusted."""
    unused = {"used": False, "since": since, "changed": []}
    try:
        since_sha = git(repo, "rev-parse", "--verify", f"{since}^{{commit}}").strip()
    except GitError:
        return {**unused, "problem": f"{since} does not resolve to a commit"}
    try:
        git(repo, "merge-base", "--is-ancestor", since_sha, head_sha)
    except GitError:
        return {**unused, "problem": f"{since} is not an ancestor of {head_sha} (the branch was rebased?)"}
    since_diff = git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", "-M", since_sha, head_sha)
    changed = [entry for entry in changed_ranges(since_diff) if entry["file"] in files]
    return {"used": True, "since": since_sha, "changed": changed}


def facts(repo: Path, base: str, head: str, since: str = "") -> dict:
    base_sha = git(repo, "rev-parse", "--verify", f"{base}^{{commit}}").strip()
    head_sha = git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").strip()
    three_dot = f"{base_sha}...{head_sha}"
    files = git(repo, "diff", "--name-only", three_dot).splitlines()
    status = git(repo, "status", "--porcelain", "--", *files).strip() if files else ""
    found = {
        "base": base_sha,
        "head": head_sha,
        "repo": repo_name(repo),
        "dirty": bool(status),
        "diffCommand": f"git diff {three_dot}",
        "shortstat": git(repo, "diff", "--shortstat", three_dot).strip(),
        "commits": git(repo, "log", "--oneline", f"{base_sha}..{head_sha}").splitlines(),
        "files": files,
        "changed": changed_ranges(git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", three_dot)),
        "guide": guide(repo, base_sha),
    }
    if since:
        found["delta"] = delta(repo, since, head_sha, files)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scope.py", description=__doc__)
    parser.add_argument("--base", required=True, help="the fixed point: a ref or SHA")
    parser.add_argument("--head", default="HEAD", help="the head under review")
    parser.add_argument("--dir", default=".", help="the checkout under review")
    parser.add_argument("--since", default="", help="the head a re-review's last round reviewed")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(facts(Path(args.dir), args.base, args.head, args.since), indent=2))
    except GitError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
