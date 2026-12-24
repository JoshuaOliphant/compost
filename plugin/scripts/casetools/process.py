# ABOUTME: Runs one project command in a clone, in its own process group with the scorer's environment kept out, and
# ABOUTME: kills the whole group when it times out or the scorer is interrupted, keeping the tail of its output.
from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

TAIL = 2000
COMMAND_TIMEOUT = 1800.0
STOP_WAIT = 10.0
# The scorer's own interpreter, git, and coverage settings must not leak into the project's commands.
LEAKY = ("VIRTUAL_ENV", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "PYTHONPATH")


def clean_env() -> dict[str, str]:
    """This process's environment without its own settings. `uv run` puts its virtualenv first on PATH as well as in
    VIRTUAL_ENV, and a project's `python3` must not resolve to it."""
    kept = {
        key: value
        for key, value in os.environ.items()
        if key not in LEAKY and not key.startswith(("COV_CORE_", "COVERAGE_"))
    }
    if (venv := os.environ.get("VIRTUAL_ENV")) and "PATH" in kept:
        own = Path(venv, "bin")
        kept["PATH"] = os.pathsep.join(part for part in kept["PATH"].split(os.pathsep) if Path(part) != own)
    return kept


def run_command(
    command: str, cwd: Path, timeout: float = COMMAND_TIMEOUT, env: dict[str, str] | None = None
) -> tuple[bool, str]:
    """Run one shell command in `cwd`; (passed, the last TAIL characters of its combined output). The command runs in
    its own process group, killed whole when it times out or the scorer is interrupted, so nothing it started lives on."""
    process = subprocess.Popen(
        ["bash", "-c", command],
        cwd=cwd,
        env=clean_env() if env is None else env,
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
