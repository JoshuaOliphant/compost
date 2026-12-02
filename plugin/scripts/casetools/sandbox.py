# ABOUTME: Throwaway clones for trials and checks: a fresh repo holding only one commit's ancestry, fetched by SHA, so
# ABOUTME: the fix is not in it (no worktree, no shared objects, no remote). Removed on exit; nothing touches the project.
from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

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


def remove(root: Path) -> None:
    """Delete a clone's directory, read-only files (module caches) included."""
    subprocess.run(["chmod", "-R", "u+w", str(root)], capture_output=True, check=False)
    shutil.rmtree(root, ignore_errors=True)


def fixed_content(repo: Path, case: Case, path: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"{case.fix}:{path}"], check=True, capture_output=True
    ).stdout


def stage_tests(clone: Path, repo: Path, case: Case, only: list[str] | None = None) -> None:
    """Write each held-back test file (or just `only`) into the clone at its fix-commit content."""
    for path in case.tests if only is None else only:
        target = clone / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(fixed_content(repo, case, path))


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
