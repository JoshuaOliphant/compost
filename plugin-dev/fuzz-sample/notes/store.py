"""The notes on disk: one JSON file, replaced whole, under a lock."""

import contextlib
import fcntl
import json
import os
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Note:
    id: int
    text: str
    base: str
    """The text both devices last agreed on: what `merge` compares each side with."""
    trashed: bool = False


@contextlib.contextmanager
def opened(home: Path) -> Iterator[dict[int, Note]]:
    """Every note by id. What the block leaves is saved, unless it raises."""
    home.mkdir(parents=True, exist_ok=True)
    with (home / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        notes = read(home / "notes.json")
        before = {i: Note(**asdict(n)) for i, n in notes.items()}
        yield notes
        if notes != before:
            write(home / "notes.json", notes)


def read(path: Path) -> dict[int, Note]:
    if not path.exists():
        return {}
    return {n["id"]: Note(**n) for n in json.loads(path.read_text(encoding="utf-8"))}


def write(path: Path, notes: dict[int, Note]) -> None:
    new = path.with_suffix(".new")
    with new.open("w", encoding="utf-8") as f:
        json.dump([asdict(n) for n in notes.values()], f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    new.replace(path)
