# ABOUTME: The rounds compost:review recorded on a branch: a git note under refs/notes/compost-review on each commit a round
# ABOUTME: ended on. review_record.py adds to it, and ready.py puts every round on a branch into one proof.
from __future__ import annotations

from pathlib import Path

import git_notes
from git_notes import REVIEW
from ready_rule import ProofError, Round, items, read_round


def held(note: str | None) -> list[dict]:
    """The rounds a note holds, in the order they were recorded, or [] when it holds nothing that reads as such."""
    try:
        return items(git_notes.json_object(note or "") or {}, "rounds")
    except ProofError:
        return []


def read(repo: Path, rev: str) -> list[dict]:
    return held(git_notes.read(repo, REVIEW, rev))


def add(repo: Path, rev: str, record: dict) -> None:
    git_notes.write(repo, REVIEW, rev, {"rounds": [*read(repo, rev), record]})


def rounds(repo: Path, commits: list[str]) -> list[Round]:
    """The rounds recorded on `commits`, in that order."""
    return [read_round(record) for sha in commits for record in read(repo, sha)]


def recorded_again(repo: Path, known: list[Round]) -> list[Round]:
    """Each record of the rounds in `known` that this clone has, on any commit. A note outlives its commit, so each is
    read by its own name, and one that doesn't read matters only when it is about one of these rounds."""
    names, comments = {one.name for one in known}, {one.comment for one in known}
    listed = git_notes.git(repo, "notes", f"--ref={REVIEW}", "list").stdout.splitlines()
    notes = (git_notes.git(repo, "cat-file", "blob", line.split()[0]).stdout for line in listed)
    about = (record for note in notes for record in held(note) if record.get("comment") in comments)
    return [one for one in map(read_round, about) if one.name in names]
