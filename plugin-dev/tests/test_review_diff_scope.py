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


def test_delta_holds_the_ranges_changed_since_an_ancestor(repo):
    change(repo)
    lines = (repo / "a.py").read_text().splitlines(keepends=True)
    lines[0] = "edited 1\n"
    (repo / "a.py").write_text("".join(lines))
    git(repo, "commit", "-q", "-am", "fix")
    facts = scope.facts(repo, "HEAD~2", "HEAD", since="HEAD~1")
    assert facts["delta"] == {
        "used": True,
        "since": scope.git(repo, "rev-parse", "HEAD~1").strip(),
        "changed": [{"file": "a.py", "lines": [[1, 1]]}],
    }


@pytest.mark.parametrize(
    ("since", "problem"),
    [("nope", "does not resolve"), ("side", "is not an ancestor of")],
)
def test_delta_is_unused_when_since_is_unknown_or_off_the_branch(repo, since, problem):
    git(repo, "branch", "side")
    git(repo, "checkout", "-q", "side")
    (repo / "side.py").write_text("s\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "side")
    git(repo, "checkout", "-q", "main")
    change(repo)
    delta = scope.facts(repo, "HEAD~1", "HEAD", since=since)["delta"]
    assert delta["used"] is False and delta["since"] == since and delta["changed"] == []
    assert problem in delta["problem"]


def test_no_delta_without_since(repo):
    change(repo)
    assert "delta" not in scope.facts(repo, "HEAD~1", "HEAD")


def test_guide_defaults_are_the_starter_compost_setup_offers(repo):
    change(repo)
    guide = scope.facts(repo, "HEAD~1", "HEAD")["guide"]
    assert guide == {
        "source": "defaults",
        "failure": "A change that breaks behaviour, loses or leaks data, or blocks a rollback.",
        "minorCap": 5,
        "skip": "Generated, vendored, and lock files, and anything a configured linter or formatter enforces.",
        "evidence": "Every behaviour claim cites a file:line, not an inference from naming.",
        "checks": "",
    }


REVIEW_MD = """# Review guide

## Failure

Anything that loses a ledger row.

## Minor cap

2

## Checks

- **csv**: Trigger: the diff writes CSV. Check: is every field escaped? Source: #12.

```markdown
## Not a heading
```
"""


def test_guide_reads_review_md_at_the_base_and_takes_unstated_sections_from_the_starter(repo):
    (repo / "REVIEW.md").write_text(REVIEW_MD)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    (repo / "REVIEW.md").write_text("## Failure\n\nBranch edits are not rules.\n")
    change(repo)
    guide = scope.facts(repo, "HEAD~1", "HEAD")["guide"]
    assert guide["source"] == "REVIEW.md"
    assert guide["failure"] == "Anything that loses a ledger row."
    assert guide["minorCap"] == 2
    assert guide["checks"].startswith("- **csv**: Trigger: the diff writes CSV.")
    assert guide["checks"].endswith("## Not a heading\n```"), "a heading inside a fence stays in its section"
    assert guide["skip"].startswith("Generated, vendored"), "a section REVIEW.md leaves out comes from the starter"
    assert "problem" not in guide


def test_guide_ignores_a_review_md_only_the_branch_adds(repo):
    (repo / "REVIEW.md").write_text(REVIEW_MD)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide on the branch")
    assert scope.facts(repo, "HEAD~1", "HEAD")["guide"]["source"] == "defaults"


def test_guide_keeps_the_default_cap_when_review_md_states_no_whole_number(repo):
    (repo / "REVIEW.md").write_text("## Minor cap\n\nfive or so\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    guide = scope.facts(repo, "HEAD~1", "HEAD")["guide"]
    assert guide["minorCap"] == 5
    assert guide["problem"] == "Minor cap 'five or so' is not a whole number; using 5"


def test_main_passes_since_through_and_prints_the_guide(repo, capsys):
    change(repo)
    argv = ["--dir", str(repo), "--base", "HEAD~1", "--since", "HEAD~1"]
    assert scope.main(argv) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["delta"]["used"] is True and printed["guide"]["source"] == "defaults"


@pytest.mark.parametrize(
    ("markdown", "sections"),
    [
        ("## A\n~~~~\n## in\n~~~ not a close\n~~~~\n## B\nb", {"a": "~~~~\n## in\n~~~ not a close\n~~~~", "b": "b"}),
        ("## A\n``` `inline` ```\n## B\nb", {"a": "``` `inline` ```", "b": "b"}),
        ("preamble\n## A\n```\n## unclosed", {"a": "```\n## unclosed"}),
    ],
    ids=[
        "a close needs the same run and nothing after",
        "a backtick after the run is inline code",
        "unclosed runs to the end",
    ],
)
def test_sections_read_fenced_headings_as_body_text(markdown, sections):
    assert scope.sections(markdown) == sections


def test_delta_pairs_a_file_renamed_since_the_last_round(repo):
    change(repo)
    git(repo, "mv", "new name.py", "renamed.py")
    lines = (repo / "renamed.py").read_text().splitlines(keepends=True)
    lines[8] = "edited 9\n"
    (repo / "renamed.py").write_text("".join(lines))
    git(repo, "commit", "-q", "-am", "rename")
    delta = scope.facts(repo, "HEAD~2", "HEAD", since="HEAD~1")["delta"]
    assert delta["changed"] == [{"file": "renamed.py", "lines": [[9, 9]]}]


@pytest.mark.parametrize("heading", ["## Minor Cap", "## Minor cap ##", "##\tminor cap", "   ## Minor cap"])
def test_guide_reads_a_heading_in_any_case_with_closing_hashes_a_tab_or_up_to_three_spaces_of_indent(repo, heading):
    (repo / "REVIEW.md").write_text(f"{heading}\n\n2\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    assert scope.facts(repo, "HEAD~1", "HEAD")["guide"]["minorCap"] == 2


def test_guide_reads_a_heading_indented_four_spaces_as_body_text(repo):
    (repo / "REVIEW.md").write_text("    ## Minor cap\n\n2\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    assert scope.facts(repo, "HEAD~1", "HEAD")["guide"]["minorCap"] == 5


def test_guide_reads_a_review_md_that_is_not_utf8(repo):
    (repo / "REVIEW.md").write_bytes(b"## Failure\n\ncaf\xe9 breaks\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    assert scope.facts(repo, "HEAD~1", "HEAD")["guide"]["failure"] == "caf\ufffd breaks"


def test_guide_keeps_a_section_review_md_states_empty(repo):
    (repo / "REVIEW.md").write_text("## Skip\n\n## Failure\n\nData loss.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    guide = scope.facts(repo, "HEAD~1", "HEAD")["guide"]
    assert guide["skip"] == "", "an empty Skip skips nothing; it is not the starter's Skip"
    assert guide["evidence"].startswith("Every behaviour claim"), (
        "a section REVIEW.md leaves out still comes from the starter"
    )


def test_a_hunk_line_that_reads_like_a_file_header_stays_in_its_file():
    diff = (
        "diff --git a/c.c b/c.c\n--- a/c.c\n+++ b/c.c\n@@ -1,0 +2 @@\n+++ count;\n"
        "@@ -9 +10,0 @@\n--- comment\n@@ -20,0 +21 @@\n+x\n"
    )
    assert scope.changed_ranges(diff) == [{"file": "c.c", "lines": [[2, 2], [10, 11], [21, 21]]}]


def test_a_level_one_heading_ends_the_section_before_it():
    assert scope.sections("## Minor cap\n\n0\n\n# Appendix\n\nnotes\n## Skip\n\nvendor/\n") == {
        "minor cap": "0",
        "skip": "vendor/",
    }


def test_a_review_md_at_the_base_that_git_cannot_read_stops_the_scope(repo, monkeypatch):
    (repo / "REVIEW.md").write_text(REVIEW_MD)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "guide")
    change(repo)
    real = scope.git

    def unreadable(where, *args):
        if args[0] == "show" and args[1].endswith(":REVIEW.md"):
            raise scope.GitError("fatal: could not fetch the blob")
        return real(where, *args)

    monkeypatch.setattr(scope, "git", unreadable)
    with pytest.raises(scope.GitError, match="could not fetch"):
        scope.facts(repo, "HEAD~1", "HEAD")
