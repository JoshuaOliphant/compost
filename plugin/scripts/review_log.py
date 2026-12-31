# ABOUTME: The rounds compost:review recorded on a branch: a git note under refs/notes/compost-review on each commit a round
# ABOUTME: ended on. review_record.py adds to it, and ready.py puts every round on a branch into one proof.
from __future__ import annotations

from pathlib import Path

import git_notes
from git_notes import REVIEW
from ready_rule import ProofError, Round, items, read_round


def read(repo: Path, rev: str) -> list[dict]:
    """The rounds recorded on `rev`, in the order they were, or [] when it holds nothing that reads as such."""
    try:
        return items(git_notes.json_object(git_notes.read(repo, REVIEW, rev) or "") or {}, "rounds")
    except ProofError:
        return []


def add(repo: Path, rev: str, record: dict) -> None:
    git_notes.write(repo, REVIEW, rev, {"rounds": [*read(repo, rev), record]})


def noted(repo: Path) -> list[str]:
    """Every commit in this clone that holds a round."""
    return [line.split()[1] for line in git_notes.git(repo, "notes", f"--ref={REVIEW}", "list").stdout.splitlines()]


def rounds(repo: Path, commits: list[str]) -> list[Round]:
    """The rounds recorded on `commits`, in that order."""
    return [read_round(record) for sha in commits for record in read(repo, sha)]
