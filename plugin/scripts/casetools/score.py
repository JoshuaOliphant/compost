# ABOUTME: Scores a clone: restores the held-back tests, runs the project's setup step, refuses a clone whose held-back
# ABOUTME: tests were removed or changed after staging, then runs every gate in order and stops at the first failure.
from __future__ import annotations

import os
import shlex
import signal
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from casetools.capture import test_modules
from casetools.gates import Gate, setup_commands
from casetools.sandbox import altered_tests, stage_tests
from casetools.store import Case

TAIL = 2000
COMMAND_TIMEOUT = 1800.0
STOP_WAIT = 10.0
# The scorer's own interpreter, git, and coverage settings must not leak into the project's commands.
LEAKY = ("VIRTUAL_ENV", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "PYTHONPATH")


@dataclass
class Score:
    solved: bool
    first_failure: str | None
    tail: str


def clean_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if key not in LEAKY and not key.startswith(("COV_CORE_", "COVERAGE_"))
    }


def run_command(command: str, cwd: Path, timeout: float = COMMAND_TIMEOUT) -> tuple[bool, str]:
    """Run one shell command in `cwd`; (passed, the last TAIL characters of its combined output). The command runs in
    its own process group, killed whole when it times out or the scorer is interrupted, so nothing it started lives on."""
    process = subprocess.Popen(
        ["bash", "-c", command],
        cwd=cwd,
        env=clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        output = stop(process)
        return False, (output.decode(errors="replace") + f"\n[timed out after {timeout:g}s]")[-TAIL:]
    except BaseException:
        stop(process)
        raise
    return process.returncode == 0, output.decode(errors="replace")[-TAIL:]


def stop(process: subprocess.Popen) -> bytes:
    """Kill `process`'s whole group and reap it; whatever it printed before."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:  # pragma: no cover - the group exited between the timeout and the kill
        pass
    try:
        output, _ = process.communicate(timeout=STOP_WAIT)
    except subprocess.TimeoutExpired as waited:
        # A descendant that left the group still holds the output pipe open; keep what was read and don't wait for it.
        process.wait()
        return waited.output or b""
    return output or b""


def score(
    clone: Path,
    repo: Path,
    case: Case,
    gates: list[Gate],
    *,
    only: list[str] | None = None,
    tamper: Callable[[Path], None] | None = None,
    timeout: float = COMMAND_TIMEOUT,
    staged: bool = True,
    command: str | None = None,
) -> Score:
    """Solved only when, with the held-back tests restored, the setup step and every gate pass. `only` restores just
    those held-back files and removes the rest (the request-only check's attribution); `staged=False` scores the
    clone's own test files with no held-back one added (the health check's bare start); `tamper` runs after setup (the
    grader control). An attempt is scored in a fresh clone with its non-test changes applied (`trial.attempt_patch`),
    so nothing it did to test files, git state or running processes reaches the score. `command` (testing.md's
    `Held-back tests:` line) replaces the gates with that one command over the held-back test files in place."""
    if not gates:
        return Score(False, "no gates: docs/agents/testing.md has no Gates table with commands", "")
    if staged:
        stage_tests(clone, repo, case, only)
    for command in setup_commands(repo, case.fix):
        passed, tail = run_command(command, clone, timeout)
        if not passed:
            return Score(False, f"setup: {command}", tail)
    if tamper:
        tamper(clone)
    altered = altered_tests(clone, repo, case) if staged and only is None else []
    if altered:
        return Score(False, f"held-back tests altered: {', '.join(altered)}", "")
    if command:
        paths = [path for path in test_modules(case) if only is None or path in only]
        gates = [Gate("held-back tests", command.replace("{tests}", " ".join(map(shlex.quote, paths))))]
    for gate in gates:
        passed, tail = run_command(gate.command, clone, timeout)
        if not passed:
            return Score(False, f"{gate.name}: {gate.command}", tail)
    return Score(True, None, tail)
