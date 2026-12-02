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

from casetools.capture import doc_at, is_test, named_test_dirs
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
SETTLE = 0.5


def reap(root: Path) -> bool:
    """Kill every process working inside `root`; whether there were any. An agent's tools can start commands in a
    session of their own (a test run), which killing the agent's group misses; they would write into the clone after
    it is deleted."""
    try:
        listing = subprocess.run([LSOF, "-a", "-d", "cwd", "-F", "pn"], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return False
    inside, pid, killed = str(root.resolve()), None, False
    for line in listing.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid and (line[1:] == inside or line[1:].startswith(inside + "/")):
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
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"{case.fix}:{path}"], check=True, capture_output=True
    ).stdout


def stage_tests(clone: Path, repo: Path, case: Case, at: str, only: list[str] | None = None) -> None:
    """Write each held-back test file (or just `only`) into the clone at its fix-commit content and mode. With `only`,
    the other held-back files go back to their version at `at`, the clone's commit, or away when they didn't exist
    there."""
    for path in case.tests:
        target = clone / path
        if only is not None and path not in only:
            if git(clone, "ls-tree", "--full-tree", "--name-only", at, "--", path):
                git(clone, "checkout", at, "--", path)
            else:
                target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fixed_content(repo, case, path))
        entry = git(repo, "ls-tree", "--full-tree", case.fix, "--", path)
        target.chmod(0o755 if entry.startswith("100755") else 0o644)


def restore_tests(clone: Path, repo: Path, case: Case, at: str) -> None:
    """Put every test file `at` (the clone's commit) tracks back as it was there, undoing what an attempt changed or
    deleted in them, committed or not (a skip, a conftest hook); test files it added, and deletions the fix made too,
    stay. Which paths are tests follows `capture.is_test`."""
    dirs = named_test_dirs(doc_at(repo, case.fix))
    removed = set(
        git(repo, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=D", case.start, case.fix).split("\0")
    )
    # Modified, deleted or retyped since `at`, in the index or the tree; an added file has nothing to go back to.
    git(clone, "add", "-A")
    changed = git(clone, "diff", "--cached", "--name-only", "-z", "--no-renames", "--diff-filter=MDT", at).split("\0")
    touched = [path for path in changed if path and path not in removed and is_test(path, dirs)]
    if touched:
        git(clone, "checkout", at, "--", *touched)


def altered_tests(clone: Path, repo: Path, case: Case) -> list[str]:
    """Held-back test files that are missing from the clone or differ from their fix-commit content."""
    return [
        path
        for path in case.tests
        if not (clone / path).is_file() or (clone / path).read_bytes() != fixed_content(repo, case, path)
    ]


def fix_patch(repo: Path, case: Case) -> bytes:
    """The fix without its held-back tests: `git diff <start> <fix>` excluding them."""
    excluded = [f":(top,literal,exclude){path}" for path in case.tests]
    return subprocess.run(
        ["git", "-C", str(repo), "diff", "--binary", case.start, case.fix, "--", ":/", *excluded],
        check=True,
        capture_output=True,
    ).stdout


def apply_patch(clone: Path, patch: bytes) -> None:
    if patch.strip():
        subprocess.run(
            ["git", "-C", str(clone), "apply", "--binary", "-"], input=patch, check=True, capture_output=True
        )
