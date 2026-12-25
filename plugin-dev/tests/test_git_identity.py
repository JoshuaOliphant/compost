# ABOUTME: Tests that the plugin suite never borrows the machine's git identity: a commit in a repo with no
# ABOUTME: user.name or user.email of its own fails on every machine, as it does in CI, not only where none is set.
import subprocess

import pytest

IDENTITY_ENV = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")


@pytest.fixture
def bare_identity(monkeypatch):
    """Clears the variables that would give git an identity, so only config can."""
    for name in IDENTITY_ENV:
        monkeypatch.delenv(name, raising=False)


def test_oli678_ac2_a_commit_in_a_repo_with_no_identity_fails_on_any_machine(tmp_path, bare_identity):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=False)

    git("init", "-q")
    (tmp_path / "f").write_text("x\n")
    git("add", "f")
    committed = git("commit", "-qm", "no identity")
    assert committed.returncode != 0, "git took an identity from outside the repo"
    assert "user.useConfigOnly" in committed.stderr or "identity" in committed.stderr.lower()


def test_oli678_ac2_a_repo_that_sets_its_own_identity_still_commits(tmp_path, bare_identity):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True)

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Tester")
    (tmp_path / "f").write_text("x\n")
    git("add", "f")
    git("commit", "-qm", "own identity")
