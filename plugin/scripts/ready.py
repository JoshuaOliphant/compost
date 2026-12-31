#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Puts the proof that verify and review ran in a pull request's text, from the records they left on the branch, and
# ABOUTME: says by the rule in ready_rule.py whether the branch is proven. `compost:finish` runs it; GitHub isn't asked.
"""CLI, run in the repo's checkout, on the branch's latest commit:

  ready.py write --body FILE [--target origin/main]
                       put the proof block in FILE, which holds the pull request's text as it is now
  ready.py check --body FILE [--target origin/main]
                       only say whether FILE's proof covers the latest commit

Each prints the verdict the ready check on GitHub will give, and `write` prints what to run for each thing missing.

Exit codes: 0 proven, 1 something is missing, 2 an error, with FILE unchanged."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import takewhile
from pathlib import Path

import git_notes
import review_log
from git_notes import VERIFY, GitError, built_on, commit_of, git, git_lines
from own_version import only_version, settles_only_version
from ready_rule import (
    After,
    Commit,
    Facts,
    Finding,
    Kind,
    Proof,
    ProofError,
    Round,
    State,
    Verdict,
    Verify,
    gathered,
    incomplete,
    judge,
    parse,
    put,
    read_verify,
    unreviewed,
)


@dataclass(frozen=True)
class Branch:
    repo: Path
    head: str
    target: str

    @cached_property
    def commits(self) -> list[Commit]:
        """The branch's own commits, oldest first, as a pull request lists them."""
        wanted = f"{self.target}..{self.head}"
        lines = git_lines(self.repo, "rev-list", "--topo-order", "--reverse", "--parents", wanted)
        return [Commit(sha, tuple(parents)) for sha, *parents in map(str.split, lines)]

    @cached_property
    def former_commits(self) -> list[str]:
        """Each commit the branch held before, as this clone remembers it, newest first, those of a lane it took in whole
        included."""
        name = git(self.repo, "symbolic-ref", "--quiet", "HEAD").stdout.strip()
        heads = set(git(self.repo, "rev-list", "--walk-reflogs", name).stdout.split()) if name else set()
        return git_lines(self.repo, "rev-list", *heads, "--not", self.target) if heads else []

    def landed(self, sha: str) -> bool:
        """Whether the target has this commit, or once held all it changed, as after a squash. It says nothing of the
        commits before it: a squash leaves no trace of what it undid."""
        if built_on(self.repo, sha, self.target):
            return True
        base = git(self.repo, "merge-base", self.target, sha).stdout.strip()
        paths = changed(self.repo, base, sha)
        # Only a commit that touched the same files can have brought the work in.
        since = ("--literal-pathspecs", "rev-list", "--first-parent", f"{base}..{self.target}", "--", *paths)
        return any(self.held_by(sha, commit) for commit in git_lines(self.repo, *since)) if paths else False

    def held_by(self, sha: str, commit: str) -> bool:
        """Whether `commit` holds all that `sha` changed, since merging it in would change nothing."""
        merged = git(self.repo, "merge-tree", "--write-tree", commit, sha).stdout.strip()
        return merged == git(self.repo, "rev-parse", f"{commit}^{{tree}}").stdout.strip()

    def has(self, one: Round) -> bool:
        return built_on(self.repo, one.base, self.head) and built_on(self.repo, one.head, self.head)


def changed(repo: Path, old: str, new: str) -> list[str]:
    return [
        path for path in git(repo, "diff", "--name-only", "--no-renames", "-z", old, new).stdout.split("\0") if path
    ]


def merges_the_target(branch: Branch, commit: Commit) -> bool:
    """Whether this commit only brings the target in: git's own merge of its parents, or that with conflicts settled in
    nothing but the changelog and version lines."""
    if len(commit.parents) != 2 or not built_on(branch.repo, commit.parents[1], branch.target):
        return False
    ours, theirs = commit.parents
    merged = git(branch.repo, "merge-tree", "--write-tree", "--name-only", "-z", ours, theirs)
    if not merged.stdout:
        raise GitError(f"git could not redo the merge {commit.sha[:7]}: {merged.stderr.strip()}")
    # The tree, then each file in conflict, up to an empty name. A conflict without markers, as over a deleted file,
    # leaves one side in the tree, so keeping that side shows no change against it.
    tree, *rest = merged.stdout.split("\0")
    by_hand = sorted({*takewhile(bool, rest), *changed(branch.repo, tree, commit.sha)})
    base = git_lines(branch.repo, "merge-base", ours, theirs)[0] if by_hand else ""
    return all(settles_only_version(branch.repo, base, ours, theirs, commit.sha, path) for path in by_hand)


def fixes_made(branch: Branch, proof: Proof) -> dict[str, str]:
    """Each commit that fixes a finding, and which. Only one made on top of what that round read counts. When the round's
    own commits were rewritten nothing shows what the new ones hold, so they need a round, and so does their fix."""
    return {
        sha: finding.id
        for one in proof.rounds
        for finding in one.findings
        if finding.outcome == "fixed"
        for sha in finding.commits
        if built_on(branch.repo, one.head, sha)
    }


def after(branch: Branch, proof: Proof) -> tuple[After, ...]:
    """Each commit no round read that needs no review of its own, and why. Any other is left out."""
    fixes, found = fixes_made(branch, proof), []
    for commit in unreviewed(replace(proof, after=()), branch.commits):
        if merges_the_target(branch, commit):
            found.append(After(commit.sha, Kind.MERGE))
        elif len(commit.parents) == 1 and (paths := changed(branch.repo, commit.parents[0], commit.sha)):
            if all(only_version(branch.repo, commit.parents[0], commit.sha, path) for path in paths):
                found.append(After(commit.sha, Kind.VERSION))
            elif commit.sha in fixes:
                found.append(After(commit.sha, Kind.FIX, fixes[commit.sha]))
    return tuple(found)


def verified(branch: Branch) -> Verify | None:
    stamp = git_notes.json_object(git_notes.read(branch.repo, VERIFY, branch.head) or "") or {}
    try:
        # Only one that names this commit: git can be set to copy notes to a rewritten one.
        return read_verify(stamp) if stamp.get("commit") == branch.head else None
    except ProofError:
        return None


def prove(branch: Branch, body: str) -> tuple[str, list[str]]:
    """`body` with the proof the branch's records give, and what to run for each thing they lack."""
    try:
        before = parse(body) or Proof()
    except ProofError:
        before = Proof()
    commits = dict.fromkeys([*branch.former_commits, *(commit.sha for commit in branch.commits)])
    held = gathered([*before.rounds, *review_log.rounds(branch.repo, list(commits))])
    if any(one.blocking for one in held):
        # Its answer may be on a commit that has merged since, or on another branch.
        names = {one.name for one in held}
        every = review_log.rounds(branch.repo, review_log.noted(branch.repo))
        held = gathered([*held, *(one for one in every if one.name in names)])
    rounds = tuple(now for now in (as_it_stands(branch, one) for one in held) if still_counts(branch, now))
    proof = Proof(verified(branch) or before.verify, rounds)
    proof = replace(proof, after=after(branch, proof) if proof.rounds else ())
    return (put(body, proof) if proof != Proof() else body), missing(branch, proof)


def still_counts(branch: Branch, one: Round) -> bool:
    """A round whose commits an amend or a rebase took off the branch read nothing that is here now. It counts for what
    it left open, unless what it read has landed, and for a fix that is here."""
    if branch.has(one):
        return True
    if one.blocking:
        return not branch.landed(one.head)
    fixes = [sha for finding in one.findings for sha in finding.commits]
    return not built_on(branch.repo, one.head, branch.head) and any(
        built_on(branch.repo, sha, branch.head) for sha in fixes
    )


def as_it_stands(branch: Branch, one: Round) -> Round:
    """`one` with each finding open again that lost a commit of its fix, since the rest may not fix it. A lost commit
    still counts while the target has it, or once it landed when the code it fixed is gone from the branch too."""

    def kept(sha: str) -> bool:
        if built_on(branch.repo, sha, branch.head):
            return True
        return branch.held_by(sha, branch.target) if branch.has(one) else branch.landed(sha)

    def now(finding: Finding) -> Finding:
        lost = finding.outcome == "fixed" and not all(map(kept, finding.commits))
        return replace(finding, outcome="open") if lost else finding

    return replace(one, findings=tuple(map(now, one.findings)))


def missing(branch: Branch, proof: Proof) -> list[str]:
    short, todo = branch.head[:7], []
    if not proof.verify or proof.verify.commit != branch.head:
        todo.append(f"No verify stamp on {short}: run compost:verify on it.")
    missed = unreviewed(proof, branch.commits)
    if not proof.rounds:
        todo.append(f"No review on record: run compost:review on the whole branch, up to {short}.")
    elif failed := incomplete(proof, missed, branch.commits):
        todo.append(f"A review is incomplete on {' and '.join(failed)}: run compost:review again for what it read.")
    elif missed:
        last = next((one.head for one in reversed(proof.rounds) if branch.has(one)), None)
        later = last and all(built_on(branch.repo, last, commit.sha) for commit in missed)
        what = f"for a short round from {last[:7]}" if last and later else "on the whole branch"
        todo.append(f"Not reviewed: {', '.join(one.sha[:7] for one in missed)}. Run compost:review {what}.")
    for one in proof.rounds:
        for finding in one.blocking:
            what = "Fix it or answer it, then record that round again."
            if not branch.has(one):
                what = "Fix it or answer it, then record that round again with --rewritten, since its commits are gone."
                what += " If its fix was merged, name the commit that merged it."
            todo.append(f"Still open: {finding.id} of round {one.round}, {one.comment}. {what}")
    return todo


def verdict(branch: Branch, body: str) -> Verdict:
    return judge(Facts(branch.head, False, body, branch.commits))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("write", "check"):
        command = commands.add_parser(name)
        command.add_argument("--body", type=Path, required=True)
        command.add_argument("--target", default="origin/main")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    try:
        branch = Branch(repo, commit_of(repo, "HEAD"), commit_of(repo, args.target))
        # Bytes, so that line endings a browser wrote stay as they are.
        body, todo = args.body.read_bytes().decode(), []
        if args.command == "write":
            body, todo = prove(branch, body)
            args.body.write_bytes(body.encode())
        said = verdict(branch, body)
    except (GitError, ProofError, OSError, UnicodeError) as error:
        print(f"ready.py: {error}", file=sys.stderr)
        return 2
    print("\n".join([*todo, f"{'Ready' if said.state is State.PROVEN else 'Not ready'}: {said.message}"]))
    return int(said.state is not State.PROVEN)


if __name__ == "__main__":
    sys.exit(main())
