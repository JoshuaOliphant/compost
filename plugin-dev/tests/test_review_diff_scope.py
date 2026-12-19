# ABOUTME: Tests scope.py, the script that gives review-changes its git facts, against real repos in tmp_path:
# ABOUTME: hunk ranges (additions, single lines, pure deletions, deleted and renamed files), repo name, dirty, exits.
import json
import subprocess

import pytest
import scope


def git(path, *args):
    subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=path, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "Tester")
    (tmp_path / "a.py").write_text("".join(f"line {n}\n" for n in range(1, 11)))
    (tmp_path / "gone.py").write_text("x\ny\n")
    (tmp_path / "old name.py").write_text("".join(f"keep {n}\n" for n in range(1, 21)))
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def change(repo):
    lines = (repo / "a.py").read_text().splitlines(keepends=True)
    lines[1] = "changed 2\n"  # one line: [2, 2]
    del lines[4]  # pure deletion after line 4: [4, 5]
    lines[7:7] = ["new a\n", "new b\n"]  # two added lines, now lines 8-9
    (repo / "a.py").write_text("".join(lines))
    (repo / "gone.py").unlink()
    git(repo, "mv", "old name.py", "new name.py")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def test_facts_reads_shas_ranges_commits_and_files(repo):
    change(repo)
    facts = scope.facts(repo, "HEAD~1", "HEAD")
    assert len(facts["base"]) == 40 and len(facts["head"]) == 40
    assert facts["repo"] == repo.name, "no origin: the top-level directory's name"
    assert facts["dirty"] is False
    assert facts["diffCommand"] == f"git diff {facts['base']}...{facts['head']}"
    assert facts["shortstat"].startswith("3 files changed")
    assert [c.split(" ", 1)[1] for c in facts["commits"]] == ["change"]
    assert sorted(facts["files"]) == ["a.py", "gone.py", "new name.py"]
    assert {c["file"]: c["lines"] for c in facts["changed"]} == {
        "a.py": [[2, 2], [4, 5], [8, 9]],
        "gone.py": [[0, 1]],
    }, "a rename with no edits has no hunks; a deleted file is a pure deletion at line 0"


def test_dirty_when_a_changed_file_has_uncommitted_edits(repo):
    change(repo)
    (repo / "a.py").write_text("edited\n")
    assert scope.facts(repo, "HEAD~1", "HEAD")["dirty"] is True


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("git@github.com:JoshuaOliphant/compost.git", "JoshuaOliphant/compost"),
        ("https://github.com/JoshuaOliphant/compost", "JoshuaOliphant/compost"),
        ("ssh://git@gitlab.example.com/group/sub/project.git", "group/sub/project"),
    ],
)
def test_repo_name_is_owner_and_name_from_origin(repo, url, name):
    git(repo, "remote", "add", "origin", url)
    assert scope.repo_name(repo) == name


def test_main_prints_json_and_exits_1_on_an_unknown_ref(repo, capsys):
    assert scope.main(["--dir", str(repo), "--base", "HEAD", "--head", "HEAD"]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == []
    assert scope.main(["--dir", str(repo), "--base", "nope"]) == 1
    assert "rev-parse" in capsys.readouterr().err
