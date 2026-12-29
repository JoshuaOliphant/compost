# ABOUTME: Reads the rounds compost:review recorded on a branch, each a git note under refs/notes/compost-review on the
# ABOUTME: commit the round ended on. review_record.py writes them, and ready.py proves a pull request with the newest.
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import git_notes
from ready_rule import ProofError, Review, read_review


def read(repo: Path, rev: str) -> Review | None:
    """The round recorded on `rev`, or None when there is none or it doesn't hold what a record must."""
    try:
        return read_review(git_notes.json_object(git_notes.read(repo, git_notes.REVIEW, rev) or ""))
    except ProofError:
        return None


def rounds(repo: Path, rev: str, since: str) -> Iterator[Review]:
    """The rounds recorded from `rev` back to `since`, both included, newest first."""
    commits = [*git_notes.git_lines(repo, "rev-list", "--topo-order", f"{since}..{rev}"), since]
    yield from (found for sha in commits if (found := read(repo, sha)))
