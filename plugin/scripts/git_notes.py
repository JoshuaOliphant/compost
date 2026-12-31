# ABOUTME: One line of JSON kept as a git note on a commit, under a ref of its own: verify's stamp and review's record.
# ABOUTME: A note is per commit, so one on an older commit never counts for a newer one.
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

VERIFY, REVIEW = "compost-verify", "compost-review"


class GitError(Exception):
    pass


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace")


def git_lines(repo: Path, *args: str) -> list[str]:
    """Runs a git command in `repo` and returns its stdout lines, raising GitError when it fails."""
    ran = git(repo, *args)
    if ran.returncode:
        raise GitError(ran.stderr.strip())
    return ran.stdout.splitlines()


def commit_of(repo: Path, rev: str) -> str:
    ran = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    if ran.returncode:
        raise GitError(f"{rev} is not a commit")
    return ran.stdout.strip()


def built_on(repo: Path, older: str, newer: str) -> bool:
    """Whether `newer` is `older` or holds it in its history."""
    return git(repo, "merge-base", "--is-ancestor", older, newer).returncode == 0


def read(repo: Path, ref: str, rev: str) -> str | None:
    """The note under `ref` on `rev`, or None when it has none."""
    shown = git(repo, "notes", f"--ref={ref}", "show", commit_of(repo, rev))
    return shown.stdout.strip() or None


def write(repo: Path, ref: str, rev: str, data: dict) -> None:
    """Notes `data` on `rev` plus the time it was written, replacing any note `ref` already has there."""
    sha = commit_of(repo, rev)
    line = json.dumps({**data, "time": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    git_lines(repo, "notes", f"--ref={ref}", "add", "--force", "--message", line, sha)


def json_object(text: str) -> dict | None:
    """`text` as one JSON object, or None when it is anything else."""
    try:
        found = json.loads(text)
    except json.JSONDecodeError:
        return None
    return found if isinstance(found, dict) else None
