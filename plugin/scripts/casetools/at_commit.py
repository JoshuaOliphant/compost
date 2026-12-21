# ABOUTME: What a full commit sha is, and a per-process memo of reads at one: a file at a full sha can't change, so
# ABOUTME: evalcases reads each one from git once per run; refs, short shas and not-found reads are read afresh.
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar, cast

T = TypeVar("T")
FULL_SHA = re.compile(r"[0-9a-f]{40}")
_AT_COMMIT: dict[tuple[str, str, str], object] = {}


def once_at_commit(repo: Path, commit: str, what: str, read: Callable[[], T]) -> T:
    """`read()`, run once per process for `what` at `commit` in `repo` when `commit` is a full sha, whose files no ref
    move can change. A ref or short sha is read afresh every time, and so is a None (nothing found there)."""
    if not FULL_SHA.fullmatch(commit):
        return read()
    key = (str(repo), commit, what)
    if key in _AT_COMMIT:
        return cast(T, _AT_COMMIT[key])
    found = read()
    if found is not None:
        _AT_COMMIT[key] = found
    return found
