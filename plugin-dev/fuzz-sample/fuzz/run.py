"""Runs one command of the app in a child process, which can be cut or held at any file it touches."""

import argparse
import contextlib
import datetime
import importlib
import os
import resource
import signal
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

Main = Callable[[list[str]], int]
TOUCHES = {"os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.link", "os.symlink", "os.truncate"}
OUTSIDE = 99
SECONDS = 20
"""A step that takes longer is stuck."""
CLOCK = {"days": 0}
"""How far ahead of today the app's clock is."""
_time, _datetime, _date = time.time, datetime.datetime, datetime.date


class Ahead(_datetime):
    @classmethod
    def now(cls, tz=None):
        return _datetime.now(tz) + datetime.timedelta(days=CLOCK["days"])


class AheadDate(_date):
    @classmethod
    def today(cls):
        return _date.today() + datetime.timedelta(days=CLOCK["days"])


argparse.ArgumentParser().format_help()  # imports what every child would otherwise import again


class Ran(NamedTuple):
    code: int
    out: str
    err: str
    cut: bool


def load(folder: Path) -> Main:
    """The `notes` package in `folder`, apart from any other copy already loaded."""
    kept = {k: sys.modules.pop(k) for k in list(sys.modules) if k.split(".")[0] == "notes"}
    sys.path.insert(0, str(folder))
    datetime.datetime, datetime.date = Ahead, AheadDate
    try:
        return importlib.import_module("notes.cli").main
    finally:
        datetime.datetime, datetime.date = _datetime, _date
        sys.path.remove(str(folder))
        for k in [k for k in sys.modules if k.split(".")[0] == "notes"]:
            del sys.modules[k]
        sys.modules.update(kept)


def watch(root: Path, at: int, act: Callable[[], None]) -> None:
    """Call `act` just before the `at`th file touched, and stop anything outside `root`."""
    count = 0

    def hook(event: str, args: tuple) -> None:
        nonlocal count
        if event == "open":
            if isinstance(args[0], int) or not args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                return
            paths = [args[0]]
        elif event in TOUCHES:
            paths = [a for a in args if isinstance(a, str | os.PathLike)]
        else:
            return
        for path in paths:
            if not Path(os.path.abspath(os.fspath(path))).is_relative_to(root):
                os.write(2, f"wrote outside: {path}".encode())
                os._exit(OUTSIDE)
        count += 1
        if count == at:
            act()

    sys.addaudithook(hook)


def start(main: Main, argv: list[str], home: str, root: Path, cut=None, hold=None):
    """`cut` is [full|kill, touch number] or [full|kill, "after N bytes"]; `hold` is
    (touch number, act)."""
    out, err, landed = os.pipe(), os.pipe(), os.pipe()
    pid = os.fork()
    if pid:
        for _, w in (out, err, landed):
            os.close(w)
        return pid, out[0], err[0], landed[0]
    code = 1
    try:
        os.dup2(out[1], 1)
        os.dup2(err[1], 2)
        sys.stdout = open(1, "w", encoding="utf-8", closefd=False)
        sys.stderr = open(2, "w", encoding="utf-8", errors="backslashreplace", closefd=False)
        sys.dont_write_bytecode = True
        os.chdir(root)
        signal.alarm(SECONDS)
        datetime.datetime, datetime.date = Ahead, AheadDate
        time.time = lambda: _time() + CLOCK["days"] * 86400
        os.environ.pop("NOTES_HOME", None)
        os.environ["HOME"] = str(root / home)  # device A keeps its notes in ~/.notes
        if home == "B":
            os.environ["NOTES_HOME"] = str(root / home / "notes")
        at, act = hold or (0, lambda: None)
        if cut and isinstance(cut[1], str):
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            if cut[0] == "kill":
                signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
            _, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
            resource.setrlimit(resource.RLIMIT_FSIZE, (int(cut[1].split()[1]), hard))
        elif cut:

            def act() -> None:
                os.write(landed[1], b"x")
                if cut[0] == "kill":
                    os.kill(os.getpid(), signal.SIGKILL)
                raise OSError(28, "No space left on device")

            at = cut[1]
        watch(root, at, act)
        try:
            code = main(argv)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
        sys.stdout.flush()
    except BaseException:
        traceback.print_exc()
        code = 1
    finally:
        with contextlib.suppress(Exception):
            sys.stderr.flush()
        os._exit(code)


def finish(pid: int, out: int, err: int, landed: int, cut=None) -> Ran:
    texts = []
    for fd in (out, err, landed):
        with open(fd, "rb") as f:
            texts.append(f.read())
    code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    by_size = bool(cut) and isinstance(cut[1], str) and code != 0
    return Ran(
        code, texts[0].decode(), texts[1].decode(errors="replace"), bool(texts[2]) or by_size
    )


def run(main: Main, argv: list[str], home: str, root: Path, cut=None) -> Ran:
    return finish(*start(main, argv, home, root, cut), cut)


def both(main: Main, one: list[str], two: list[str], at: int, home: str, root: Path):
    """Two at once: `one` waits at its `at`th file until `two` is done, or is waiting for it."""
    held, go = os.pipe(), os.pipe()

    def wait() -> None:
        os.write(held[1], b"x")
        os.read(go[0], 1)

    first = start(main, one, home, root, hold=(at, wait))
    os.close(held[1])
    os.read(held[0], 1)
    second = start(main, two, home, root)
    until = time.monotonic() + 0.05
    while (
        time.monotonic() < until
        and os.waitid(os.P_PID, second[0], os.WEXITED | os.WNOHANG | os.WNOWAIT) is None
    ):
        time.sleep(0.002)
    os.write(go[1], b"x")
    for fd in (held[0], *go):
        os.close(fd)
    return finish(*first), finish(*second)
