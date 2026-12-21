# ABOUTME: The case store, and the only code that reads or writes it: one JSON file per case, kept outside the project
# ABOUTME: in a per-repo directory (keyed by the normalized origin URL) so nothing lands in a work repo or its clones.
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, TypeVar, cast
from collections.abc import Callable

State = Literal["captured", "healthy", "unhealthy", "review", "admitted"]
STATES: tuple[State, ...] = ("captured", "healthy", "unhealthy", "review", "admitted")
RequestSource = Literal["issue", "pr-description"]
HOME_VAR = "COMPOST_CASES_HOME"


class CaseFileError(Exception):
    """A case file, or the store's index, that can't be read or written; `path` and `reason` say which and why."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


@dataclass
class Case:
    """One merged change re-posed as a task: start from `start`, do what `request` asks, judged by `tests` from `fix`."""

    id: str
    start: str
    fix: str
    request: str
    request_source: RequestSource
    tests: list[str]
    issue: str | None = None
    pr: int | None = None
    branch: str | None = None
    state: State = "captured"
    flagged: list[dict] = field(default_factory=list)
    rulings: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)

    def note(self, kind: str, **detail) -> None:
        """Append a dated event (a check's verdict, a ruling, an attempt's cost) to the case's history."""
        self.history.append({"at": now(), "kind": kind, "detail": detail})

    def move(self, state: State, kind: str, **detail) -> Case:
        self.state = state
        self.note(kind, state=state, **detail)
        return self


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def git(repo: Path, *args: str) -> str:
    """stdout of a git command in `repo`; raises CalledProcessError with stderr when it fails."""
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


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


def repo_key(repo: Path) -> str:
    """The normalized URL of `origin` (`host/owner/name`, lowercased, no scheme, user, port or .git), else the repo
    root's path, so every clone and worktree of one project shares a store."""
    root = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    found = subprocess.run(
        ["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True, check=False
    )
    url = found.stdout.strip()
    if found.returncode or not url:
        return str(Path(root).resolve().parent) if root.endswith("/.git") else str(Path(root).resolve())
    url = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url)
    url = re.sub(r"^[^@/]*@", "", url)
    url = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", url)
    url = re.sub(r"^([^/:]+):\d+/", r"\1/", url)
    url = url.removesuffix("/").removesuffix(".git")
    return url.lower()


def home() -> Path:
    return Path(os.environ.get(HOME_VAR) or Path.home() / ".claude" / "compost-cases").expanduser().resolve()


def slug(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", key).strip("-").lower()


def _index() -> dict[str, str]:
    path = home() / "stores.json"
    if not path.exists():
        return {}
    try:
        index = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaseFileError(path, f"unreadable store index: {error}") from None
    if not isinstance(index, dict):
        raise CaseFileError(path, "the store index must be a JSON object")
    return index


def recorded(repo: Path) -> bool:
    return repo_key(repo) in _index()


def store_dir(repo: Path) -> Path:
    """Where `repo`'s cases live: the location recorded for its key, else `<home>/<slug of key>/`. A location inside
    the repository (a relative or in-repo COMPOST_CASES_HOME, a hand-edited index) is refused."""
    key = repo_key(repo)
    chosen = _index().get(key)
    return outside(repo, Path(chosen).expanduser().resolve() if chosen else home() / slug(key))


def outside(repo: Path, path: Path) -> Path:
    """`path`, when it lies outside every checkout of `repo` (this worktree and the main one); else CaseFileError, since
    the agent under test, or a commit, must never see the store."""
    tops = {Path(git(repo, "rev-parse", "--show-toplevel")).resolve()}
    common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if common.name == ".git":  # the main checkout of a linked worktree; a bare repository has none
        tops.add(common.parent)
    for top in tops:
        if path == top or top in path.parents:
            raise CaseFileError(path, f"the store must live outside the repository {top}")
    return path


def record_store(repo: Path, path: Path) -> None:
    """Record `path` as `repo`'s store. A path inside the repository is refused: the agent under test must not see it."""
    path = outside(repo, path.expanduser().resolve())
    index = _index()
    index[repo_key(repo)] = str(path)
    _write(home() / "stores.json", index)


def _write(path: Path, data: object) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(data, indent=2) + "\n")
        partial.replace(path)
    except OSError as error:
        raise CaseFileError(path, f"can't write: {error.strerror or error}") from None


def case_path(store: Path, case_id: str) -> Path:
    return store / "cases" / f"{case_id}.json"


def from_dict(data: dict, path: Path) -> Case:
    names = {item.name for item in fields(Case)}
    try:
        case = Case(**{key: value for key, value in data.items() if key in names})
    except TypeError as error:
        raise CaseFileError(path, f"not a case: {error}") from None
    if case.state not in STATES:
        raise CaseFileError(path, f"unknown state {case.state!r}")
    return case


def load_case(store: Path, case_id: str) -> Case:
    path = case_path(store, case_id)
    if not path.exists():
        raise CaseFileError(path, f"no case {case_id} in the store")
    return _read(path)


def _read(path: Path) -> Case:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaseFileError(path, f"unreadable case: {error}") from None
    if not isinstance(data, dict):
        raise CaseFileError(path, "a case file must hold a JSON object")
    return from_dict(data, path)


def load_cases(store: Path) -> list[Case]:
    """Every case in the store, oldest file name first; one unparseable file raises CaseFileError naming it."""
    folder = store / "cases"
    return [_read(path) for path in sorted(folder.glob("*.json"))] if folder.is_dir() else []


def save_case(store: Path, case: Case) -> None:
    _write(case_path(store, case.id), asdict(case))


def save_run(store: Path, results: dict) -> Path:
    """Save a run under its timestamp. A second run in the same second gets a suffix that sorts after the first, so
    no run ever replaces another."""
    stamp = now().replace(":", "")
    path, extra = store / "runs" / f"{stamp}.json", 0
    while path.exists():
        extra += 1
        path = store / "runs" / f"{stamp}~{extra:03d}.json"
    _write(path, results)
    return path


def runs(store: Path) -> list[dict]:
    """Every readable saved run, newest first."""
    paths = sorted((store / "runs").glob("*.json")) if (store / "runs").is_dir() else []
    found = []
    for path in reversed(paths):
        try:
            found.append(json.loads(path.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    return found


def last_run(store: Path) -> dict | None:
    """The newest complete run. One that was interrupted or stopped for budget is kept in the store and skipped here."""
    return next((run for run in runs(store) if not run.get("incomplete")), None)


def append_history(store: Path, row: dict) -> None:
    """Add one release row to the store's history: one JSON object per line, never rewritten."""
    path = store / "history.jsonl"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as sink:
            sink.write(json.dumps(row) + "\n")
    except OSError as error:
        raise CaseFileError(path, f"can't write: {error.strerror or error}") from None


def load_history(store: Path) -> list[dict]:
    """The release rows in the order they were run."""
    path = store / "history.jsonl"
    try:
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    except (OSError, json.JSONDecodeError) as error:
        raise CaseFileError(path, f"unreadable: {error}") from None


def save_meta(store: Path, name: str, data: dict) -> None:
    """A small record about the store as a whole, such as the last backfill's scan counts."""
    _write(store / f"{name}.json", data)


def load_meta(store: Path, name: str) -> dict:
    path = store / f"{name}.json"
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except (OSError, json.JSONDecodeError) as error:
        raise CaseFileError(path, f"unreadable: {error}") from None
