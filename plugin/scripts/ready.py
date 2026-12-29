#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Puts the proof that verify and review ran in a pull request's text, from the records they left on the branch, and
# ABOUTME: says by the rule in ready_rule.py whether the branch is proven. `compost:finish` runs it; GitHub isn't asked.
"""CLI, run in the repo's checkout, on the branch's latest commit:

  ready.py write --body FILE [--target origin/main] [--fix <commit>=<finding id>]
                       put the proof block in FILE, which holds the pull request's text as it is now
  ready.py check --body FILE [--target origin/main]
                       only say whether FILE's proof covers the latest commit

Each prints the verdict the ready check on GitHub will give, and `write` prints what to run for each thing missing.
`--fix` names a commit made after the last round for one of its findings, when the round's record doesn't list it.

Exit codes: 0 proven, 1 something is missing, 2 an error, with FILE unchanged."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, replace
from itertools import dropwhile
from pathlib import Path, PurePosixPath

import git_notes
import review_log
from git_notes import VERIFY, GitError, built_on, commit_of, git, git_lines
from ready_rule import (
    After,
    Commit,
    Facts,
    Kind,
    Proof,
    ProofError,
    Review,
    State,
    Verdict,
    Verify,
    judge,
    parse,
    put,
    read_verify,
    unreviewed,
)

VERSION_LINE = re.compile(r"""\s*(\w+\.)?["']?_{0,2}version_{0,2}["']?\s*[:=]\s*["'][^"']*["'],?\s*""")


@dataclass(frozen=True)
class Branch:
    repo: Path
    head: str
    target: str

    @property
    def fork(self) -> str:
        return git_lines(self.repo, "merge-base", self.target, self.head)[0]

    def commits(self, since: str | None = None) -> list[Commit]:
        """The branch's own commits, oldest first: all of them, as a pull request lists them, or those after `since`."""
        left_out = [f"^{self.target}", *([f"^{since}"] if since else [])]
        lines = git_lines(self.repo, "rev-list", "--topo-order", "--reverse", "--parents", self.head, *left_out)
        return [Commit(sha, tuple(parents)) for sha, *parents in map(str.split, lines)]


def changed(repo: Path, old: str, new: str) -> list[str]:
    return [
        path for path in git(repo, "diff", "--name-only", "--no-renames", "-z", old, new).stdout.split("\0") if path
    ]


def only_version(repo: Path, old: str, new: str, path: str) -> bool:
    """Whether `path` is the changelog, or differs between the two only on lines that hold a version."""
    if PurePosixPath(path).name.upper().startswith("CHANGELOG"):
        return True
    diff = git_lines(repo, "diff", "-U0", "--no-color", "--no-ext-diff", old, new, "--", path)
    body = [line for line in dropwhile(lambda line: not line.startswith("@@"), diff) if line[:1] in ("+", "-")]
    return bool(body) and all(VERSION_LINE.fullmatch(line[1:]) for line in body)


def merges_the_target(branch: Branch, commit: Commit) -> bool:
    """Whether this commit only brings the target in: git's own merge of its parents, or that with conflicts settled in
    nothing but the changelog and version lines."""
    if len(commit.parents) != 2 or not built_on(branch.repo, commit.parents[1], branch.target):
        return False
    ours, theirs = commit.parents
    merged = git(branch.repo, "merge-tree", "--write-tree", ours, theirs)
    if not merged.stdout:
        raise GitError(f"git could not redo the merge {commit.sha[:7]}: {merged.stderr.strip()}")
    return all(
        any(only_version(branch.repo, parent, commit.sha, path) for parent in commit.parents)
        for path in changed(branch.repo, merged.stdout.split("\n", 1)[0], commit.sha)
    )


def after(branch: Branch, review: Review) -> tuple[After, ...]:
    """Each commit since the reviewed one that needs no review of its own, and why. Any other is left out."""
    fixes = {sha: finding.id for finding in review.findings for sha in finding.commits}
    found = []
    for commit in branch.commits(since=review.head):
        if merges_the_target(branch, commit):
            found.append(After(commit.sha, Kind.MERGE))
        elif len(commit.parents) == 1 and (paths := changed(branch.repo, commit.parents[0], commit.sha)):
            if all(only_version(branch.repo, commit.parents[0], commit.sha, path) for path in paths):
                found.append(After(commit.sha, Kind.VERSION))
            elif commit.sha in fixes:
                found.append(After(commit.sha, Kind.FIX, fixes[commit.sha]))
    return tuple(found)


def verified(branch: Branch) -> Verify | None:
    stamp = git_notes.json_object(git_notes.read(branch.repo, VERIFY, branch.head) or "")
    try:
        return read_verify({**stamp, "commit": branch.head}) if stamp else None
    except ProofError:
        return None


def reviewed(branch: Branch, before: Review | None) -> Review | None:
    """The branch's last review: the newest record here, or the one the pull request already carries when that is newer
    or this clone has none."""
    here = next(review_log.rounds(branch.repo, branch.head, branch.fork), None)
    if here is None or (before and before.head != here.head and built_on(branch.repo, here.head, before.head)):
        return before if before and built_on(branch.repo, before.head, branch.head) else here
    return here


def with_fixes(review: Review, fixes: dict[str, str]) -> Review:
    """`review` with each commit in `fixes` listed under the finding it fixed."""
    known = {finding.id for finding in review.findings}
    if unknown := sorted(set(fixes.values()) - known):
        raise ProofError(f"the review has no finding {unknown[0]}")
    listed = tuple(
        replace(finding, outcome="fixed", commits=finding.commits + more)
        if (more := tuple(sha for sha, name in fixes.items() if name == finding.id))
        else finding
        for finding in review.findings
    )
    return replace(review, findings=listed)


def prove(branch: Branch, body: str, fixes: dict[str, str]) -> tuple[str, list[str]]:
    """`body` with the proof the branch's records give, and what to run for each thing they lack."""
    try:
        before = parse(body) or Proof()
    except ProofError:
        before = Proof()
    short, todo = branch.head[:7], []
    verify = verified(branch)
    if not verify:
        todo.append(f"No verify stamp on {short}: run compost:verify on it.")
    review = reviewed(branch, before.review)
    if not review or review.failed:
        why = f"The last review is incomplete on {' and '.join(review.failed)}" if review else "No review on record"
        todo.append(f"{why}: run compost:review on the whole branch, up to {short}.")
        review = before.review
    else:
        review = with_fixes(review, fixes)
        review = replace(review, after=after(branch, review))
        if missed := [commit.sha for commit in unreviewed(review, branch.commits())]:
            older = any(built_on(branch.repo, sha, review.base) for sha in missed)
            what = "on the whole branch" if older else f"for a short round from {review.head[:7]}"
            todo.append(f"Not reviewed: {', '.join(sha[:7] for sha in missed)}. Run compost:review {what}.")
    proof = Proof(verify or before.verify, review)
    return (put(body, proof) if proof != Proof() else body), todo


def verdict(branch: Branch, body: str) -> Verdict:
    return judge(Facts(branch.head, False, body, branch.commits()))


def fix(repo: Path, given: str) -> tuple[str, str]:
    sha, _, name = given.partition("=")
    return commit_of(repo, sha), name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("write", "check"):
        command = commands.add_parser(name)
        command.add_argument("--body", type=Path, required=True)
        command.add_argument("--target", default="origin/main")
    commands.choices["write"].add_argument("--fix", action="append", default=[], metavar="COMMIT=FINDING")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        branch = Branch(repo, commit_of(repo, "HEAD"), commit_of(repo, args.target))
        body, todo = args.body.read_text(), []
        if args.command == "write":
            body, todo = prove(branch, body, dict(fix(repo, given) for given in args.fix))
            args.body.write_text(body)
        said = verdict(branch, body)
    except (GitError, ProofError, OSError) as error:
        print(f"ready.py: {error}", file=sys.stderr)
        return 2
    print("\n".join([*todo, f"{'Ready' if said.state is State.PROVEN else 'Not ready'}: {said.message}"]))
    return int(said.state is not State.PROVEN)


if __name__ == "__main__":
    sys.exit(main())
