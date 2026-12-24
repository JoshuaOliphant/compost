"""Hunts for failures in made-up cases, and for the planted bugs."""

import shutil
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from hypothesis import HealthCheck, Phase, given, seed, settings

from fuzz.play import CASES, play, smallest
from fuzz.run import Main, load

ROOT = Path(__file__).resolve().parents[1]


def batch(number: int, histories: int, test: Callable[[list[dict]], None]) -> None:
    settings(max_examples=histories, database=None, deadline=None, phases=(Phase.generate,),
             suppress_health_check=list(HealthCheck))(seed(number)(given(CASES)(test)))()  # fmt: skip


def hunt(start: int, known: set[str], minutes: float = 60, batches: int = 10**9, size: int = 200):
    """The smallest case of each new name, and how often each thing was done."""
    app = load(ROOT)
    found: dict[str, list[dict]] = {}
    did: Counter[str] = Counter()
    until = time.monotonic() + minutes * 60

    def test(case: list[dict]) -> None:
        if time.monotonic() > until:
            return
        player = play(app, case)
        did.update(player.did, histories=1)
        for name in sorted(player.failed.keys() - known - found.keys()):
            name, small = smallest(app, case, name)
            if name not in known:
                found.setdefault(name, small)

    for number in range(start, start + batches):
        batch(number, size, test)
        if time.monotonic() > until:
            break
    return found, did


def plant(folder: Path, file: str, *changes: str) -> Main:
    """The app with each `old, new` pair of `changes` put in."""
    shutil.copytree(ROOT / "notes", folder / "notes", ignore=shutil.ignore_patterns("__pycache__"))
    path = folder / "notes" / f"{file}.py"
    source = path.read_text()
    for old, new in zip(changes[::2], changes[1::2], strict=True):
        if source.count(old) != 1:
            raise ValueError(f"the code to break is there {source.count(old)} times: {old}")
        source = source.replace(old, new)
    path.write_text(source)
    return load(folder)


def seen(bug: tuple[str, ...], known: set[str], histories: int = 1500) -> tuple[int, str]:
    """How many histories it took to see `bug`, and the name it got. (0, "") when it went unseen, or
    why it no longer fits the code.

    A `known` name doesn't count: a run would pass over it."""
    with tempfile.TemporaryDirectory(prefix="notes-bug-") as folder:
        try:
            main, clean = plant(Path(folder), *bug[1:]), load(ROOT)
        except ValueError as why:
            return 0, str(why)
        count, names = 0, set()

        def test(case: list[dict]) -> None:
            nonlocal count, names
            if names:
                return
            count += 1
            if failed := play(main, case).failed.keys() - known:
                names = failed - play(clean, case).failed.keys()

        for number in range(histories // 100):
            batch(number, 100, test)
            if names:
                return count, min(names)
    return 0, ""
