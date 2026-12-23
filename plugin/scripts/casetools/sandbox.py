# ABOUTME: Throwaway clones for trials and checks: a fresh repo holding only one commit's ancestry, fetched by SHA, so
# ABOUTME: the fix is not in it (no worktree, no shared objects, no remote). Removed on exit; nothing touches the project.
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from casetools.at_commit import once_at_commit
from casetools.store import Case, git

UPLOAD_PACK = "git -c uploadpack.allowAnySHA1InWant=true upload-pack"


@contextmanager
def clone_at(repo: Path, commit: str) -> Generator[Path]:
    """A clone of `repo` checked out at `commit`, holding only that commit's history, named like the project and
    deleted however the block exits. It has no remote and no FETCH_HEAD, so nothing in it points back at the project."""
    top = Path(git(repo, "rev-parse", "--show-toplevel"))
    sha = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
    root = Path(tempfile.mkdtemp(prefix="compost-case-"))
    clone = root / top.name
    try:
        subprocess.run(["git", "init", "-q", str(clone)], check=True, capture_output=True)
        git(clone, "fetch", "-q", "--no-tags", "--upload-pack", UPLOAD_PACK, top.as_uri(), sha)
        git(clone, "checkout", "-q", "--detach", "FETCH_HEAD")
        (clone / ".git" / "FETCH_HEAD").unlink()
        for key, value in (("user.name", "compost case"), ("user.email", "case@compost.invalid")):
            git(clone, "config", key, value)
        git(clone, "config", "commit.gpgsign", "false")
        yield clone
    finally:
        remove(root)


LSOF = "lsof"
LSOF_WAIT = 30.0
PROC = Path("/proc")
SETTLE = 0.5


def working_in(root: Path) -> list[int]:
    """Processes whose working directory is `root` or under it: from lsof, else (no lsof, or it hung) from /proc."""
    inside = str(root.resolve())

    def within(path: str) -> bool:
        return path == inside or path.startswith(inside + "/")

    try:
        listing = subprocess.run(
            [LSOF, "-b", "-w", "-a", "-d", "cwd", "-F", "pn"],
            capture_output=True,
            text=True,
            timeout=LSOF_WAIT,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        found = []
        for link in PROC.glob("[0-9]*/cwd"):
            with contextlib.suppress(OSError):
                if within(os.readlink(link)):
                    found.append(int(link.parent.name))
        return found
    pids, pid = [], None
    for line in listing.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid and within(line[1:]):
            pids.append(pid)
    return pids


def reap(root: Path) -> bool:
    """Kill every process working inside `root`; whether there were any. An agent's tools can start commands in a
    session of their own (a test run), which killing the agent's group misses; they would write into the clone after
    it is deleted."""
    killed = False
    for pid in working_in(root):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)
            killed = True
    return killed


def remove(root: Path) -> None:
    """Delete a clone's directory, read-only files (module caches) included, after killing what still works in it;
    when something did, again after it has had a moment to die, in case it wrote into the clone meanwhile."""
    for _ in range(3):
        killed = reap(root)
        if killed:
            time.sleep(SETTLE)
        subprocess.run(["chmod", "-R", "u+w", str(root)], capture_output=True, check=False)
        shutil.rmtree(root, ignore_errors=True)
        if not killed:
            return


def fixed_content(repo: Path, case: Case, path: str) -> bytes:
    return once_at_commit(
        repo,
        case.fix,
        f"blob:{path}",
        lambda: (
            subprocess.run(
                ["git", "-C", str(repo), "show", f"{case.fix}:{path}"], check=True, capture_output=True
            ).stdout
        ),
    )


def stage_tests(clone: Path, repo: Path, case: Case, only: list[str] | None = None) -> None:
    """Write each held-back test file (or just `only`, removing the other held-back files) into the clone at its
    fix-commit content and mode."""
    for path in case.tests:
        target = clone / path
        if only is not None and path not in only:
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fixed_content(repo, case, path))
        entry = once_at_commit(
            repo, case.fix, f"ls-tree:{path}", lambda: git(repo, "ls-tree", "--full-tree", case.fix, "--", path)
        )
        target.chmod(0o755 if entry.startswith("100755") else 0o644)


def altered_tests(clone: Path, repo: Path, case: Case) -> list[str]:
    """Held-back test files that are missing from the clone or differ from their fix-commit content."""
    return [
        path
        for path in case.tests
        if not (clone / path).is_file() or (clone / path).read_bytes() != fixed_content(repo, case, path)
    ]


def fix_patch(repo: Path, case: Case, tests: bool = False) -> bytes:
    """The fix without its held-back tests (`git diff <start> <fix>` excluding them), or with them when `tests`."""
    excluded = [] if tests else [f":(top,literal,exclude){path}" for path in case.tests]
    return subprocess.run(
        ["git", "-C", str(repo), "diff", "--binary", "--no-ext-diff", "--no-textconv", case.start, case.fix]
        + ["--", ":/", *excluded],
        check=True,
        capture_output=True,
    ).stdout


def apply_patch(clone: Path, patch: bytes) -> None:
    """Apply `patch` to a fresh clone's working tree and index, so a file it adds is tracked as the fix commit
    tracks it (a test may ask git for it)."""
    if patch.strip():
        subprocess.run(
            ["git", "-C", str(clone), "apply", "--binary", "--index", "-"], input=patch, check=True, capture_output=True
        )
