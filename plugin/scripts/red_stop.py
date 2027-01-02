# ABOUTME: The red stop: an unattended compost run that tries to stop with a fast gate failing is sent back to fix it.
# ABOUTME: Off unless the gate record at the run's base says on. Three send-backs in a row, then the run may stop.
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

import gate_record
from casetools.backfill import default_ref
from claude_config import config_dir, session_transcript
from gate_record import Result
from tracker import known_session
from transcript import IMPLEMENT, attended_short_path, loads, typed, unattended

STATES = Path.home() / ".cache" / "compost" / "red-stop"
RUNS = (IMPLEMENT, "compost:sift")
SEND_BACKS = 3
# The background tasks that are workers of a run. A shell or a monitor is not one: a dev server left running would
# otherwise keep the red stop from ever checking.
WORKERS = {"subagent", "teammate", "workflow", "cloud session"}
# Set in an eval trial's environment to the path of a gate record: turns the red stop on for a headless trial whose
# repo, at a past commit, never recorded it. Ignored when the project's own settings name it.
SWITCH = "COMPOST_RED_STOP_EVAL"
SETTINGS = ("settings.json", "settings.local.json")
PLUGIN_ROOT = Path(__file__).resolve().parents[1]


class RedStopError(Exception):
    pass


class StopOutcome(StrEnum):
    PASSED = "passed"
    SENT_BACK = "sent back"
    GAVE_UP = "gave up"
    UNCHANGED = "skipped as unchanged"
    STILL_RED = "still red after a give-up"
    TIMED_OUT = "timed out"
    NO_FAST_GATE = "no fast gate"
    ERROR = "error"


@dataclass(frozen=True)
class Verdict:
    """What the red stop decided. `reason` sends the run back; `notice` goes to the user as the run stops."""

    outcome: StopOutcome
    place: Place
    failed: list[str] = field(default_factory=list)
    reason: str | None = None
    notice: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class Place:
    """Where a run works: the root of its checkout, the ref its branch started from (None when no default branch can be
    found), and, when the run recorded it, its compost session and the time."""

    tree: Path
    base: str | None
    run: str | None = None
    at: str = ""


@dataclass
class State:
    """What the red stop remembers about one Claude session, for the run that started at transcript entry `run`."""

    run: int = -1
    in_a_row: int = 0
    sent_back: int = 0
    gave_up: bool = False
    green: str = ""
    red: str = ""
    failed: list[str] = field(default_factory=list)
    # The stop guard sends a stop back once, unless what sent this one back before was the red stop alone.
    nudge_left: bool = False


def session_file(session: str, suffix: str) -> Path:
    return STATES / f"{re.sub(r'[^A-Za-z0-9_-]', '_', session)}.{suffix}.json"


def load_state(session: str) -> State:
    try:
        return State(**json.loads(session_file(session, "state").read_text()))
    except (OSError, ValueError, TypeError):
        return State()


def save_state(session: str, state: State) -> None:
    write_json(session_file(session, "state"), asdict(state))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n")


def git(tree: Path, *args: str, env: Mapping[str, str] | None = None) -> str:
    done = subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, check=False, env=env)
    if done.returncode:
        raise RedStopError(f"git {args[0]} failed in {tree}: {done.stderr.strip()}")
    return done.stdout.strip()


def quiet_git(tree: Path, *args: str) -> str | None:
    try:
        return git(tree, *args)
    except RedStopError:
        return None


def run_start(entries: list[dict]) -> int | None:
    """The entry that loaded the current run's first skill. A load after the user sent something starts a new run; one
    the agent makes by itself (sift loading implement, a reload after an early finish) carries on the run it is in."""
    start, spoken = None, False
    for index, entry in enumerate(entries):
        said = typed(entry)
        if any(loads(entry, skill) for skill in RUNS) and (start is None or spoken or said):
            start, spoken = index, False
        elif said:
            spoken = True
    return start


def workers_running(hook: dict) -> bool:
    return any(task.get("type") in WORKERS for task in hook.get("background_tasks") or [])


def workplace(session: str, cwd: str | None, since: str) -> Place | None:
    """What the run that loaded at `since` recorded when it set up its branch, else the stop's own checkout and the
    default branch. An earlier run of the session may have worked elsewhere, so its record counts for nothing. None
    outside a git repository."""
    try:
        recorded = Place(**json.loads(session_file(session, "place").read_text()))
        if Path(recorded.tree).is_dir() and moment(recorded.at) >= moment(since):
            return replace(recorded, tree=Path(recorded.tree))
    except (OSError, ValueError, TypeError):
        pass
    top = quiet_git(Path(cwd), "rev-parse", "--show-toplevel") if cwd and Path(cwd).is_dir() else None
    return Place(Path(top), default_branch(Path(top))) if top else None


def moment(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


def default_branch(tree: Path) -> str | None:
    named = default_ref(tree)
    candidates = [named] if named != "HEAD" else ["origin/main", "origin/master", "main", "master"]
    return next((ref for ref in candidates if quiet_git(tree, "rev-parse", "--verify", "--quiet", ref)), None)


def content(tree: Path) -> str:
    """The git tree id of everything in the checkout that git doesn't ignore, untracked files included, committed or
    not, or a name of its own when git can't add it all. Built in a throwaway index and object store, so the repo's own are never written."""
    with tempfile.TemporaryDirectory(prefix="compost-red-stop-") as scratch:
        index, objects = Path(scratch, "index"), Path(scratch, "objects")
        objects.mkdir()
        own = Path(tree, git(tree, "rev-parse", "--git-path", "index"))
        if own.is_file():
            index.write_bytes(own.read_bytes())
        env = {
            **os.environ,
            "GIT_INDEX_FILE": str(index),
            "GIT_OBJECT_DIRECTORY": str(objects),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(Path(tree, git(tree, "rev-parse", "--git-path", "objects"))),
        }
        try:
            git(tree, "-c", "core.looseCompression=0", "add", "--all", env=env)
        except RedStopError:
            # Such as an untracked repository with no commit in it. Named like no other, so the gates run every time.
            return f"unreadable-{uuid4()}"
        return git(tree, "write-tree", env=env)


def eval_record(environ: Mapping[str, str], tree: Path) -> str | None:
    """The gate record the eval switch names. A repo can set variables for a session through its own settings files, so
    the switch counts for nothing when one of them mentions it."""
    path = environ.get(SWITCH)
    if not path:
        return None
    projects = {tree, Path(environ.get("CLAUDE_PROJECT_DIR") or tree)}
    files = [project / ".claude" / name for project in projects for name in SETTINGS]
    if any(file.is_file() and names_switch(file.read_text(errors="replace")) for file in files):
        return None
    return Path(path).read_text()


def names_switch(settings: str) -> bool:
    """Whether a settings file mentions the switch, read as JSON so an escaped letter can't hide it. A file that doesn't
    parse counts as naming it."""
    try:
        return SWITCH in json.dumps(json.loads(settings))
    except ValueError:
        return True


def record_at_base(place: Place) -> tuple[str, str]:
    """The commit the run's branch forked from, and testing.md as it stood there (empty when it had none)."""
    if place.base is None:
        return "", ""
    fork = git(place.tree, "merge-base", place.base, "HEAD")
    return fork, quiet_git(place.tree, "show", f"{fork}:{gate_record.TESTING_DOC}") or ""


def check(hook: dict, entries: list[dict], state: State) -> Verdict | None:
    """The verdict on this stop, or None for a stop the red stop leaves alone. Updates `state`. What costs nothing is
    asked first, so an ordinary session pays only for reading its own transcript."""
    start = run_start(entries)
    if start is None or not unattended(entries[start + 1 :]) or workers_running(hook):
        return None
    # Once the run was sent back the line comes too late: a run can't print its way out of a red gate.
    sent_back = state.run == start and state.sent_back
    if attended_short_path(entries, since=start) and not sent_back:
        return None
    place = None
    try:
        place = workplace(str(hook.get("session_id")), hook.get("cwd"), str(entries[start].get("timestamp")))
        return judge(place, state, start) if place else None
    except Exception as error:  # noqa: BLE001 - the red stop fails open: whatever breaks it, the run may stop.
        return broke(place or Place(Path(str(hook.get("cwd"))), None), error)


def broke(place: Place, error: Exception) -> Verdict:
    return Verdict(StopOutcome.ERROR, place, error=f"{type(error).__name__}: {error}")


def judge(place: Place, state: State, start: int) -> Verdict | None:
    doc = eval_record(os.environ, place.tree)
    found = content(place.tree) if doc is not None else ""
    if doc is None:
        fork, doc = record_at_base(place)
        if not gate_record.red_stop_on(doc):
            return None
        found = content(place.tree)
        if found == git(place.tree, "rev-parse", f"{fork}^{{tree}}"):
            return None
    recorded = gate_record.rows(doc)
    gates = json.dumps([[row.name, row.command] for row in recorded if row.fast])

    def key(tree_id: str) -> str:
        return hashlib.sha256(f"{tree_id}\n{gates}".encode()).hexdigest()

    if not any(row.fast for row in recorded):
        return Verdict(StopOutcome.NO_FAST_GATE, place)
    if state.run != start:
        vars(state).update(vars(State(run=start, nudge_left=state.nudge_left)))
    if key(found) == state.green:
        return Verdict(StopOutcome.UNCHANGED, place)
    if state.gave_up and key(found) == state.red:
        return Verdict(StopOutcome.STILL_RED, place, state.failed)
    result = gate_record.run_fast(recorded, place.tree, gate_record.BUDGET)
    if result.timed_out:
        return Verdict(StopOutcome.TIMED_OUT, place, result.failed_names)
    # Keyed again after the run, so a file a gate itself writes doesn't read as a change the run made.
    after = key(content(place.tree))
    if not result.failed:
        state.in_a_row, state.gave_up, state.green, state.red, state.failed = 0, False, after, "", []
        return Verdict(StopOutcome.PASSED, place)
    state.green, state.red, state.failed = "", after, result.failed_names
    if state.gave_up:
        return Verdict(StopOutcome.STILL_RED, place, result.failed_names)
    if state.in_a_row >= SEND_BACKS:
        state.gave_up = True
        return Verdict(StopOutcome.GAVE_UP, place, result.failed_names, notice=give_up_notice(result))
    state.in_a_row += 1
    state.sent_back += 1
    return Verdict(StopOutcome.SENT_BACK, place, result.failed_names, reason=send_back(result, state))


def give_up_notice(result: Result) -> str:
    return (
        f"compost red stop: this run was sent back {SEND_BACKS} times in a row and stopped with these gates still "
        f"failing: {', '.join(result.failed_names)}."
    )


def send_back(result: Result, state: State) -> str:
    parts = [
        (
            f"compost red stop: this run is unattended and tried to stop with failing gates (send-back {state.in_a_row} "
            f"of {SEND_BACKS} in a row). Fix the cause and carry on to where the run should end. Never get past this by "
            "weakening, skipping or removing a check."
        ),
        *(f"{failure.name} failed (`{failure.command}`):\n{failure.output.rstrip()}" for failure in result.failed),
        f"Failed:\n{gate_record.failure_list(result.failed)}",
    ]
    if result.slow:
        parts.append(f"Not run here, because they are slow: {', '.join(result.slow)}. compost:verify runs them.")
    record = (
        "Keep the red stop record on the issue you are working, one comment for the whole run (with no issue, in your "
        "replies), and in the pull request's "
        f"Risk section once one is open, as compost:implement's references/red-stop.md says: sent back {state.sent_back} in total, failing now {', '.join(result.failed_names)}."
    )
    if state.in_a_row == SEND_BACKS:
        record = (
            f"This is the last send-back: your next stop goes through whatever the gates say. {record} If you can't get "
            "them green, record there that the run gave up and which gates still fail, before you stop."
        )
    return "\n\n".join([*parts, record])


def line(verdict: Verdict, session: str) -> str:
    failed = f"; failed: {', '.join(verdict.failed)}" if verdict.failed else ""
    error = f"; {verdict.error}" if verdict.error else ""
    where = f"session {session}; run {compost_session(verdict.place) or 'none'}; repo {verdict.place.tree}"
    return f"red stop: {verdict.outcome}; {where}{failed}{error}"


def compost_session(place: Place) -> str | None:
    """The id that tags the run's comments. The hook runs outside the run's own shell, so a second session in the clone
    is known only from what it recorded."""
    try:
        return place.run or known_session(lambda args: git(place.tree, *args[1:]))
    except RedStopError:
        return None


def start(base: str, cwd: Path, environ: Mapping[str, str] = os.environ, root: Path = PLUGIN_ROOT) -> str:
    """Records the tree and base a run works on for this Claude session, and says whether the red stop will act."""
    tree = Path(git(cwd, "rev-parse", "--show-toplevel"))
    place = Place(tree, base, compost_session(Place(tree, base)))
    session = environ.get("CLAUDE_CODE_SESSION_ID", "")
    switched = eval_record(environ, tree)
    # Read before anything is recorded, so a base that doesn't exist never replaces the one the hook finds by itself.
    doc = record_at_base(place)[1] if switched is None else switched
    if session:
        write_json(
            session_file(session, "place"), {**asdict(place), "tree": str(tree), "at": datetime.now(UTC).isoformat()}
        )
    if switched is None and not gate_record.red_stop_on(doc):
        return "red stop: off"
    recorded = gate_record.rows(doc)
    fast = [row.name for row in recorded if row.fast]
    slow = [row.name for row in recorded if not row.fast]
    if why := obstacle(session, fast, environ, root):
        return f"red stop: on in this repo, but not in force for this run: {why}"
    left_out = f"; not run at a stop: {', '.join(slow)}" if slow else ""
    return f"red stop: on, runs {', '.join(fast)}{left_out}"


def obstacle(session: str, fast: list[str], environ: Mapping[str, str], root: Path) -> str | None:
    """Why the red stop can't act in this session, or None when it can."""
    hooks = root / "hooks" / "hooks.json"
    if not hooks.is_file() or "stop_hook.py" not in hooks.read_text():
        return "the installed compost ships no Stop hook"
    if not fast:
        return f"{gate_record.TESTING_DOC} marks no gate fast at the base"
    if not session_transcript(session, config_dir(environ)):
        return "this session keeps no transcript on disk, so the Stop hook can't tell a run is on"
    return None
