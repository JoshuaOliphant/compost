# ABOUTME: Tests ready.py's command line in real throwaway repos: the proof block it writes from verify's stamp and review's
# ABOUTME: record, what it names when one is missing, and which commits after a review it accounts for.
import json
from pathlib import Path

import git_notes
import pytest
import ready
import review_record
import stamp
from conftest import commit, run_git
from ready_rule import Facts, Kind, State, judge, parse

AXES = {"Standards": "completed", "Spec": "completed"}
STAMP = {"gates": "6/6", "ac": "3/3", "mutants": "9/9", "rung": "ran"}
MANIFEST = '{\n  "name": "app",\n  "version": "%s"\n}\n'


LOCK = '{"version": "%s", "packages": {"": {"version": "%s"}, "node_modules/x": {"version": "%s"}}}\n'
PROJECT = '[project]\nname = "app"\nversion = "%s"\n\n[tool.dep]\nversion = "%s"\n'
CRATE = '[package]\nname = "app"\nversion = "%s"\n\n[dependencies.serde]\nversion = "%s"\n'
UV_LOCK = (
    '[[package]]\nname = "app"\nversion = "%s"\nsource = { editable = "." }\n\n'
    '[[package]]\nname = "x"\nversion = "%s"\nsource = { registry = "https://pypi.org/simple" }\n'
)
CRATE_LOCK = (
    '[[package]]\nname = "app"\nversion = "%s"\n\n'
    '[[package]]\nname = "serde"\nversion = "%s"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n'
)
POLICY = 'rule = """\n__version__ = "%s"\n"""\n__version__ = "%s"\n'
DATED = '[project]\nname = "app"\nversion = "%s"\n\n[tool.app]\ncutoff = %s\n'
VERSIONED = {
    "app/__init__.py": '"""App."""\n__version__ = "1.0.0"\n',
    "package-lock.json": LOCK % ("1.0.0", "1.0.0", "4.0.0"),
    "pyproject.toml": PROJECT % ("1.0.0", "2.0"),
    "Cargo.toml": CRATE % ("1.0.0", "1.0"),
    "uv.lock": UV_LOCK % ("1.0.0", "2.0"),
    "VERSION": "1.0.0\n",
    "API_LEVEL": "1.0.0\n",
    "policy.py": POLICY % ("1.0.0", "1.0.0"),
    "tool/pyproject.toml": DATED % ("1.0.0", "2027-01-01"),
    "old.py": 'print "old"\n__version__ = "1.0.0"\n',
    "é.py": '# é\n# é\né = "é"; __version__ = "1.0.0"  # é\n',
    "Cargo.lock": CRATE_LOCK % ("1.0.0", "1.0"),
    "package.json": '{"exports": {"import": "b", "default": "a"}}\n',
}


class Pull:
    """A branch off origin's main in a clone, with the text of its pull request in a file."""

    def __init__(self, repo: Path, body: Path, monkeypatch):
        self.repo, self.body, self.monkeypatch = repo, body, monkeypatch
        self.enter(repo)
        self.base = run_git(repo, "rev-parse", "origin/main")

    def enter(self, repo: Path) -> None:
        self.repo = repo
        self.monkeypatch.chdir(repo)

    @property
    def head(self) -> str:
        return run_git(self.repo, "rev-parse", "HEAD")

    def commit(self, files: dict[str, str], message="work") -> str:
        return commit(self.repo, files, message)

    def stamp(self, **changed) -> None:
        assert stamp.main(["write", "--json", json.dumps(STAMP | changed)]) == 0

    def review(self, head: str | None = None, *options: str, **changed) -> None:
        data = {
            "base": self.base,
            "head": head or self.head,
            "round": 1,
            "path": "workflow",
            "axes": AXES,
            "built_in": "ran",
            "comment": "https://linear.app/x/issue/OLI-1",
        } | changed
        assert review_record.main(["write", *options, "--json", json.dumps(data)]) == 0

    def move_main(self, files: dict[str, str]) -> None:
        """Lands a commit on origin's main, as a merged pull request would, and fetches it."""
        branch = run_git(self.repo, "branch", "--show-current")
        run_git(self.repo, "switch", "-q", "--detach", "origin/main")
        commit(self.repo, files, "on main")
        run_git(self.repo, "push", "-q", "origin", "HEAD:main")
        run_git(self.repo, "switch", "-q", branch)

    @property
    def proof(self):
        found = parse(self.body.read_text())
        assert found is not None
        return found

    @property
    def later(self) -> list[tuple[str, Kind, str]]:
        return [(one.commit, one.kind, one.finding) for one in self.proof.after]


@pytest.fixture
def pull(tmp_path, work_repo, monkeypatch) -> Pull:
    commit(work_repo, {"plugin.json": MANIFEST % "1.0.0", "CHANGELOG.md": "# 1.0.0\n"}, "release")
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    run_git(tmp_path, "clone", "-q", "--bare", str(work_repo), str(origin))
    identified_clone(origin, clone)
    run_git(clone, "switch", "-q", "-c", "export")
    body = tmp_path / "body.md"
    body.write_text("Adds export.\n\nCloses #1\n")
    made = Pull(clone, body, monkeypatch)
    made.commit({"export.py": "print('a')\n"})
    return made


def identified_clone(origin: Path, clone: Path) -> None:
    run_git(origin.parent, "clone", "-q", str(origin), str(clone))
    for name, value in (("user.email", "t@example.com"), ("user.name", "Tester"), ("commit.gpgsign", "false")):
        run_git(clone, "config", name, value)


def run(pull: Pull, *argv: str, command="write") -> int:
    return ready.main([command, "--body", str(pull.body), *argv])


def test_ac6_the_block_holds_what_verify_and_review_recorded_and_the_rest_of_the_text_stays(pull, capsys):
    pull.stamp()
    pull.review(findings=[{"id": "S1", "severity": "major", "outcome": "refuted"}])
    capsys.readouterr()
    assert run(pull) == 0
    assert capsys.readouterr().out == f"Ready: proven: verify and review cover {pull.head[:7]}\n"
    verify, (review,) = pull.proof.verify, pull.proof.rounds
    assert (verify.commit, verify.gates, verify.ac, verify.rung) == (pull.head, "6/6", "3/3", "ran")
    assert (review.head, review.round, review.path, review.comment) == (
        pull.head,
        1,
        "workflow",
        "https://linear.app/x/issue/OLI-1",
    )
    assert [one.outcome for one in review.findings] == ["refuted"]
    written = pull.body.read_text()
    assert written.startswith("Adds export.\n\nCloses #1\n\n<!-- compost-proof")
    assert run(pull) == 0
    assert pull.body.read_text() == written


def test_ac7_with_no_record_no_line_is_written_and_the_answer_names_the_skill_and_the_commit(pull, capsys):
    before = pull.body.read_text()
    assert run(pull) == 1
    short = pull.head[:7]
    assert capsys.readouterr().out.splitlines() == [
        f"No verify stamp on {short}: run compost:verify on it.",
        f"No review on record: run compost:review on the whole branch, up to {short}.",
        "Not ready: no proof from verify or review",
    ]
    assert pull.body.read_text() == before


@pytest.mark.parametrize("held_before", [False, True])
def test_ac2_an_incomplete_round_and_what_it_found_are_never_left_out(pull, capsys, held_before):
    pull.stamp()
    if held_before:
        pull.review()
        assert run(pull) == 0
    found = {"id": "2-S1", "severity": "blocker", "outcome": "open"}
    pull.review(round=2, axes=AXES | {"Spec": "failed: the issue could not be read"}, findings=[found])
    assert run(pull) == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Still open: 2-S1 of round 2, https://linear.app/x/issue/OLI-1. Fix it or answer it, then record that round "
        "again.",
        "Not ready: review is incomplete on Spec; review has 1 open finding",
    ]
    pull.review(
        round=2, axes=AXES | {"Spec": "failed: the issue could not be read"}, findings=[found | {"outcome": "refuted"}]
    )
    pull.review(round=3)
    assert run(pull) == 0


def test_a_stamp_without_what_the_proof_shows_is_no_stamp(pull, capsys):
    pull.stamp(gates=None)
    assert run(pull) == 1
    assert "No verify stamp" in capsys.readouterr().out


def test_ac10_a_fix_the_record_names_still_counts(pull):
    reviewed = pull.head
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix S1")
    pull.review(reviewed, findings=[{"id": "S1", "severity": "major", "outcome": "fixed", "commits": [fixed]}])
    pull.stamp()
    assert run(pull) == 0
    assert pull.later == [(fixed, Kind.FIX, "S1")]


def test_ac10_a_later_fix_counts_once_its_round_is_recorded_again(pull):
    reviewed, still_open = pull.head, {"id": "S1", "severity": "major", "outcome": "open"}
    pull.review(findings=[still_open, {"id": "S2", "severity": "minor", "outcome": "parked"}])
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix S1")
    pull.stamp()
    assert run(pull) == 1
    pull.review(reviewed, findings=[still_open | {"outcome": "fixed", "commits": [fixed]}])
    assert run(pull) == 0
    assert pull.later == [(fixed, Kind.FIX, "S1")]
    assert {one.id: one.outcome for (held,) in [pull.proof.rounds] for one in held.findings} == {
        "S1": "fixed",
        "S2": "parked",
    }


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"plugin.json": MANIFEST % "1.1.0", "CHANGELOG.md": "# 1.1.0\n\n# 1.0.0\n"}, id="both"),
        pytest.param({"docs/changelog.md": "# 1.1.0\n"}, id="a-new-changelog"),
        pytest.param({"app/__init__.py": '"""App."""\n__version__ = "1.1.0"\n'}, id="a-python-version"),
        pytest.param(
            {"é.py": '# é\n# é\né = "é"; __version__ = "1.1.0"  # é\n'}, id="a-python-version-beside-other-words"
        ),
        pytest.param({"tool/pyproject.toml": DATED % ("1.1.0", "2027-01-01")}, id="a-version-in-a-file-with-a-date"),
        pytest.param({"pyproject.toml": PROJECT % ("1!1.0", "2.0")}, id="a-python-projects-version-with-an-epoch"),
        pytest.param({"package-lock.json": LOCK % ("1.1.0", "1.1.0", "4.0.0")}, id="npms-lock"),
        pytest.param({"pyproject.toml": PROJECT % ("1.1.0", "2.0")}, id="a-python-project"),
        pytest.param({"Cargo.toml": CRATE % ("1.1.0", "1.0")}, id="a-crate"),
        pytest.param({"uv.lock": UV_LOCK % ("1.1.0", "2.0")}, id="uvs-lock"),
        pytest.param({"Cargo.lock": CRATE_LOCK % ("1.1.0", "1.0")}, id="a-crates-lock"),
        pytest.param({"CHANGELOG": "1.1.0\n"}, id="a-changelog-with-no-extension"),
        pytest.param({"VERSION": "1.1.0\n"}, id="a-version-file"),
    ],
)
def test_ac10_a_version_and_changelog_commit_still_counts(pull, files):
    pull.commit(VERSIONED)
    pull.review()
    bumped = pull.commit(files, "bump")
    pull.stamp()
    assert run(pull) == 0
    assert pull.later == [(bumped, Kind.VERSION, "")]


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"plugin.json": '{\n  "name": "other",\n  "version": "1.1.0"\n}\n'}, id="a-version-and-more"),
        pytest.param({"CHANGELOG.md": "# 1.1.0\n", "export.py": "print('b')\n"}, id="a-changelog-and-code"),
        pytest.param({"export.py": "print('a')\nprint('b')\n"}, id="code"),
        pytest.param({"Cargo.lock": CRATE_LOCK % ("1.0.0", "2.0")}, id="a-dependency-in-a-crates-lock"),
        pytest.param({"bin/changelog": "#!/bin/sh\n"}, id="a-script-called-changelog"),
        pytest.param({"package.json": '{"exports": {"default": "a", "import": "b"}}\n'}, id="keys-in-another-order"),
        pytest.param({"src/changelog.py": "import os\n"}, id="code-named-like-a-changelog"),
        pytest.param({"changelog_parser.md": "Run this.\n"}, id="a-doc-named-like-a-changelog"),
        pytest.param({"pyproject.toml": PROJECT % ("1.0.0", "3.0")}, id="a-dependency-in-a-python-project"),
        pytest.param({"Cargo.toml": CRATE % ("1.0.0", "2.0")}, id="a-dependencys-version"),
        pytest.param({"package-lock.json": LOCK % ("1.0.0", "1.0.0", "5.0.0")}, id="a-dependency-in-npms-lock"),
        pytest.param({"uv.lock": UV_LOCK % ("1.0.0", "3.0")}, id="a-dependency-in-uvs-lock"),
        pytest.param({"settings.json": '{"version": "2"}\n'}, id="a-version-of-something-else"),
        pytest.param({"app/plugin.json": MANIFEST % "1.0.0"}, id="a-new-manifest"),
        pytest.param({"plugin.json": "{"}, id="a-broken-manifest"),
        pytest.param({"plugin.json": "[1]"}, id="a-manifest-that-is-no-object"),
        pytest.param({"VERSION": "ask the release desk\n"}, id="no-version-in-the-version-file"),
        pytest.param({"API_LEVEL": "2.0.0\n"}, id="a-version-in-a-file-of-another-name"),
        pytest.param({"policy.py": POLICY % ("1.1.0", "1.0.0")}, id="a-line-of-text-that-reads-like-a-version"),
        pytest.param({"policy.py": POLICY % ("1.0.0", "latest")}, id="no-version-in-a-python-version"),
        pytest.param({"pyproject.toml": PROJECT % ("latest", "2.0")}, id="no-version-in-a-projects-version"),
        pytest.param({"tool/pyproject.toml": DATED % ("1.1.0", '"2027-01-01"')}, id="a-date-made-text"),
        pytest.param({"tool/pyproject.toml": DATED % ("1.1.0", "2028-01-01")}, id="another-date"),
        pytest.param({"é.py": '# é\n# é\né = "e"; __version__ = "1.1.0"  # é\n'}, id="a-python-version-and-more"),
        pytest.param(
            {"é.py": '# é\n# é\né = "é"; __version__ = """1.1.0\n"""  # é\n'}, id="a-python-version-over-two-lines"
        ),
        pytest.param({"old.py": 'print "old"\n__version__ = "1.1.0"\n'}, id="python-that-does-not-parse"),
        pytest.param({"export.py": f"a = {'1+' * 20_000}1\n"}, id="python-too-deep-to-parse"),
        pytest.param({"export.py": "if a:\n pass\n" + "elif a:\n pass\n" * 20_000}, id="python-too-long-to-parse"),
    ],
)
def test_ac10_any_other_commit_needs_a_short_round(pull, capsys, files):
    pull.commit(VERSIONED)
    pull.review()
    reviewed = pull.head
    more = pull.commit(files, "more")
    pull.stamp()
    assert run(pull) == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [
        f"Not reviewed: {more[:7]}. Run compost:review for a short round from {reviewed[:7]}.",
        f"Not ready: not reviewed: {more[:7]}",
    ]
    assert pull.later == []


def test_an_empty_commit_is_not_accounted_for_either(pull):
    pull.review()
    run_git(pull.repo, "commit", "-q", "--allow-empty", "-m", "again")
    pull.stamp()
    assert run(pull) == 1


def merge(pull: Pull, settled: dict[str, str] | None = None) -> str:
    """Merges origin's main, with `settled` as the text of the files in conflict."""
    if settled is None:
        run_git(pull.repo, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
        return pull.head
    with pytest.raises(Exception, match="merge"):
        run_git(pull.repo, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
    return pull.commit(settled, "Merge origin/main")


def test_ac10_a_clean_merge_of_the_target_still_counts(pull):
    pull.review()
    pull.move_main({"other.py": "print('other')\n"})
    merged = merge(pull)
    pull.stamp()
    assert run(pull) == 0
    assert pull.later == [(merged, Kind.MERGE, "")]


def test_ac10_a_merge_that_settles_only_the_version_and_the_changelog_still_counts(pull):
    pull.commit({"plugin.json": MANIFEST % "1.1.0", "CHANGELOG.md": "# 1.1.0 export\n\n# 1.0.0\n"})
    pull.review()
    pull.move_main({"plugin.json": MANIFEST % "1.1.0 ", "CHANGELOG.md": "# 1.1.0 other\n\n# 1.0.0\n"})
    merged = merge(
        pull,
        {"plugin.json": MANIFEST % "1.2.0", "CHANGELOG.md": "# 1.2.0 export\n\n# 1.1.0 other\n\n# 1.0.0\n"},
    )
    pull.stamp()
    assert run(pull) == 0
    assert pull.later == [(merged, Kind.MERGE, "")]


SETTINGS = '{\n  "version": "%s",\n  "name": "app",\n  "strict": %s\n}\n'


def test_ac10_line_endings_do_not_hide_that_a_merge_settled_only_the_version(pull):
    def version(number: str) -> dict[str, str]:
        return {"v.py": f'__version__ = "{number}"\r\nname = "app"\r\n'}

    pull.commit(version("1.1"))
    pull.review()
    pull.move_main(version("1.2"))
    merge(pull, version("1.3"))
    pull.stamp()
    assert run(pull) == 1  # both sides added the file, so there is no text of it before them to merge from

    pull.review(round=2)
    pull.commit(version("1.4"))
    pull.review(round=3)
    pull.move_main(version("1.2.1"))
    merge(pull, version("1.5"))
    pull.stamp()
    assert run(pull) == 0


@pytest.mark.parametrize(("kept", "proven"), [("true", True), ("false", False)])
def test_ac10_a_merge_that_settles_the_version_keeps_what_the_target_changed_beside_it(pull, kept, proven):
    pull.move_main({"plugin.json": SETTINGS % ("1.0.0", "false")})
    merge(pull)
    pull.commit({"plugin.json": SETTINGS % ("1.1.0", "false")})
    pull.review()
    pull.move_main({"plugin.json": SETTINGS % ("1.0.1", "true")})
    merge(pull, {"plugin.json": SETTINGS % ("1.2.0", kept)})
    pull.stamp()
    assert run(pull) == int(not proven)


def change_bytes(pull: Pull) -> None:
    (pull.repo / "menu.py").write_bytes(b"# caf\xe8\n")


def change_line_endings(pull: Pull) -> None:
    (pull.repo / "export.py").write_bytes(b"print('a')\r\n")


def change_mode(pull: Pull) -> None:
    (pull.repo / "export.py").chmod(0o755)


def run_the_changelog(pull: Pull) -> None:
    (pull.repo / "CHANGELOG.md").chmod(0o755)


@pytest.mark.parametrize("change", [change_bytes, change_line_endings, change_mode, run_the_changelog])
def test_a_change_that_text_does_not_show_needs_a_round_too(pull, change):
    (pull.repo / "menu.py").write_bytes(b"# caf\xe9\n")
    pull.commit({}, "menu")
    pull.review()
    change(pull)
    more = pull.commit({}, "unseen")
    pull.stamp()
    assert run(pull) == 1
    assert judge(Facts(more, False, pull.body.read_text(), ready_commits(pull))).message == f"not reviewed: {more[:7]}"


def drop(pull: Pull) -> None:
    run_git(pull.repo, "rm", "-q", "other.py")


def change_picture(pull: Pull) -> None:
    (pull.repo / "a.bin").write_bytes(b"\0theirs")


@pytest.mark.parametrize("theirs", [drop, change_picture])
def test_ac10_a_conflict_that_leaves_no_markers_needs_a_short_round_too(pull, theirs):
    """Git's own merge holds one side of these, so keeping that side looks like no change to it."""
    run_git(pull.repo, "switch", "-q", "--detach", "origin/main")
    (pull.repo / "a.bin").write_bytes(b"\0first")
    commit(pull.repo, {"other.py": "print('other')\n"}, "both files")
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    run_git(pull.repo, "switch", "-q", "export")
    merge(pull)
    (pull.repo / "a.bin").write_bytes(b"\0ours")
    pull.commit({"other.py": "print('ours')\n"})
    pull.review()
    run_git(pull.repo, "switch", "-q", "--detach", "origin/main")
    theirs(pull)
    commit(pull.repo, {}, "on main")
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    run_git(pull.repo, "switch", "-q", "export")
    merge(pull, {})
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def test_ac10_a_merge_with_any_other_conflict_settled_by_hand_needs_a_short_round(pull):
    pull.review()
    pull.move_main({"export.py": "print('theirs')\n"})
    merge(pull, {"export.py": "print('both')\n"})
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


@pytest.mark.parametrize("path", ["plugin.json", "CHANGELOG.md"])
def test_ac10_a_merge_that_makes_a_version_file_a_program_needs_a_short_round(pull, path):
    pull.commit({path: "# 1.1.0\n" if path == "CHANGELOG.md" else MANIFEST % "1.1.0"}, "bump")
    pull.review()
    pull.move_main({path: "# 1.2.0\n" if path == "CHANGELOG.md" else MANIFEST % "1.2.0"})
    merge(pull, {path: "# 1.3.0\n" if path == "CHANGELOG.md" else MANIFEST % "1.3.0"})
    (pull.repo / path).chmod(0o755)
    run_git(pull.repo, "commit", "-q", "-a", "--amend", "--no-edit")
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def point(pull: Pull, version: str) -> None:
    (pull.repo / "VERSION").unlink(missing_ok=True)
    (pull.repo / "VERSION").symlink_to(version)
    pull.commit({}, f"point at {version}")


def test_a_version_file_that_points_at_another_file_is_never_only_a_version(pull):
    pull.commit({f"{n}.0": f"rules {n}\n" for n in (1, 2, 3)}, "rules")
    point(pull, "1.0")
    pull.review()
    point(pull, "2.0")
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def test_a_merge_that_points_a_version_file_elsewhere_needs_a_short_round(pull):
    pull.commit({f"{n}.0": f"rules {n}\n" for n in (1, 2)}, "rules")
    point(pull, "1.0")
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    base = pull.head
    pull.commit({"work.py": "print('work')\n"})
    pull.review(base=base)
    pull.move_main({"other.py": "print('other')\n"})
    merge(pull)
    (pull.repo / "VERSION").unlink()
    (pull.repo / "VERSION").symlink_to("2.0")
    run_git(pull.repo, "commit", "-q", "-a", "--amend", "--no-edit")
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


@pytest.mark.parametrize("outcome", ["parked", "refuted"])
def test_only_a_fixed_finding_has_a_fix(pull, outcome):
    pull.review()
    reviewed = pull.head
    more = pull.commit({"export.py": "print('b')\n"}, "more")
    pull.review(reviewed, findings=[{"id": "S1", "severity": "minor", "outcome": outcome, "commits": [more]}])
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def test_ac10_a_clean_merge_with_something_slipped_in_needs_a_short_round(pull):
    pull.review()
    pull.move_main({"other.py": "print('other')\n"})
    merge(pull)
    (pull.repo / "export.py").write_text("print('slipped in')\n")
    run_git(pull.repo, "commit", "-q", "-a", "--amend", "--no-edit")
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def test_ac10_a_merge_of_another_branch_is_not_the_targets(pull):
    pull.review()
    run_git(pull.repo, "switch", "-q", "-c", "lane", "origin/main")
    lane = pull.commit({"lane.py": "print('lane')\n"})
    run_git(pull.repo, "switch", "-q", "export")
    run_git(pull.repo, "merge", "-q", "--no-ff", "--no-edit", "lane")
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []
    assert judge(Facts(pull.head, False, pull.body.read_text(), ready_commits(pull))).message.startswith(
        f"not reviewed: {lane[:7]}"
    )


def ready_commits(pull: Pull):
    return ready.Branch(pull.repo, pull.head, "origin/main").commits


def test_reviews_of_each_issue_add_up_to_the_whole_branch_and_one_does_not(pull, capsys):
    first = pull.head
    second = pull.commit({"second.py": "print('second')\n"})
    pull.review(base=first, findings=[{"id": "B1", "severity": "minor", "outcome": "parked"}])
    pull.stamp()
    assert run(pull) == 1
    assert f"Not reviewed: {first[:7]}. Run compost:review on the whole branch." in capsys.readouterr().out
    pull.review(first, findings=[{"id": "A1", "severity": "major", "outcome": "refuted"}], comment="https://x/A")
    assert run(pull) == 0
    assert [(one.base, one.head, one.findings[0].id) for one in pull.proof.rounds] == [
        (first, second, "B1"),
        (pull.base, first, "A1"),
    ]
    assert f"read up to {first[:7]}. Findings: 1 refuted. [Its comment](https://x/A)." in pull.body.read_text()
    written = pull.body.read_text()
    assert run(pull) == 0
    assert pull.body.read_text() == written


def test_a_failed_round_reads_nothing_until_it_is_run_again(pull):
    first = pull.head
    pull.review(axes=AXES | {"Spec": "failed: no answer"})
    second = pull.commit({"second.py": "print('second')\n"})
    pull.review(base=first, round=2)
    pull.stamp()
    assert run(pull) == 1
    assert judge(Facts(second, False, pull.body.read_text(), ready_commits(pull))).message == (
        "review is incomplete on Spec"
    )
    pull.review(first, round=2)
    assert run(pull) == 0


def test_ac8_and_ac11_a_session_without_the_notes_carries_the_review_on_and_verifies_for_itself(pull, tmp_path, capsys):
    pull.review()
    pull.stamp()
    assert run(pull) == 0
    run_git(pull.repo, "push", "-q", "origin", "export")
    elsewhere = tmp_path / "elsewhere"
    identified_clone(tmp_path / "origin.git", elsewhere)
    run_git(elsewhere, "switch", "-q", "export")
    reviewed = pull.head
    pull.enter(elsewhere)

    assert run(pull, command="check") == 0

    bumped = pull.commit({"CHANGELOG.md": "# 1.1.0\n"}, "bump")
    assert run(pull) == 1
    assert f"No verify stamp on {bumped[:7]}: run compost:verify on it." in capsys.readouterr().out
    assert pull.proof.verify.commit == reviewed
    assert (pull.proof.rounds[0].head, pull.later) == (reviewed, [(bumped, Kind.VERSION, "")])

    pull.stamp(ac="4/4")
    assert run(pull) == 0
    assert (pull.proof.verify.commit, pull.proof.verify.ac) == (bumped, "4/4")


@pytest.fixture
def two_clones(pull, tmp_path) -> tuple[Path, Path]:
    """The pull request's branch in two clones, as two sessions have it. Neither sees the other's notes."""
    run_git(pull.repo, "push", "-q", "origin", "export")
    elsewhere = tmp_path / "elsewhere"
    identified_clone(tmp_path / "origin.git", elsewhere)
    run_git(elsewhere, "switch", "-q", "export")
    return pull.repo, elsewhere


@pytest.mark.parametrize("last", ["open", "refuted"])
def test_the_outcome_recorded_last_holds_whichever_session_writes_the_proof(pull, two_clones, last):
    first = {"open": "refuted", "refuted": "open"}[last]
    here, elsewhere = two_clones
    for repo, outcome in ((here, first), (elsewhere, last)):
        pull.enter(repo)
        pull.stamp()
        pull.review(findings=[{"id": "S1", "severity": "major", "outcome": outcome}])
        run(pull)
    pull.enter(here)
    assert run(pull) == int(last == "open")
    assert [one.outcome for held in pull.proof.rounds for one in held.findings] == [last]


def test_an_id_two_sessions_both_used_names_two_findings(pull, two_clones, capsys):
    here, elsewhere = two_clones
    pull.review(findings=[{"id": "1-S1", "severity": "blocker", "outcome": "parked"}])
    pull.stamp()
    assert run(pull) == 1
    pull.enter(elsewhere)
    first = pull.head
    more = pull.commit({"export.py": "print('b')\n"})
    pull.review(base=first, findings=[{"id": "1-S1", "severity": "minor", "outcome": "fixed", "commits": [more]}])
    pull.stamp()
    assert run(pull) == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Still open: 1-S1 of round 1, https://linear.app/x/issue/OLI-1. Fix it or answer it, then record that round "
        "again.",
        "Not ready: review has 1 open finding",
    ]


def test_a_session_without_the_stamp_is_not_told_to_verify_a_proven_commit_again(pull, two_clones, capsys):
    pull.review()
    pull.stamp()
    assert run(pull) == 0
    pull.enter(two_clones[1])
    capsys.readouterr()
    assert run(pull) == 0
    assert capsys.readouterr().out == f"Ready: proven: verify and review cover {pull.head[:7]}\n"


def test_the_line_endings_a_browser_wrote_stay(pull):
    pull.body.write_bytes(b"Adds export.\r\n\r\nCloses #1\r\n")
    pull.review()
    run(pull)
    assert pull.body.read_bytes().startswith(b"Adds export.\r\n\r\nCloses #1\r\n\n<!-- compost-proof")


def test_an_open_finding_outlives_the_commit_it_was_found_on(pull, capsys):
    first = pull.head
    pull.review()
    pull.commit({"second.py": "print('second')\n"})
    found_on, found = pull.head, {"id": "2-B1", "severity": "blocker", "outcome": "parked"}
    pull.review(round=2, findings=[found])
    pull.stamp()
    assert run(pull) == 1
    run_git(pull.repo, "commit", "-q", "--amend", "-m", "reworded")
    pull.stamp()
    pull.review(base=first, round=3)
    pull.review(round=4)
    capsys.readouterr()
    assert run(pull) == 1
    assert capsys.readouterr().out.splitlines() == [
        "Still open: 2-B1 of round 2, https://linear.app/x/issue/OLI-1. Fix it or answer it, then record that round "
        "again with --rewritten, since its commits are gone. If its fix was merged, name the commit that merged it.",
        "Not ready: review has 1 open finding",
    ]
    pull.review(found_on, "--rewritten", round=2, findings=[found | {"outcome": "refuted"}])
    assert run(pull) == 0
    assert [one.round for one in pull.proof.rounds] == [1, 3, 4]


def amended(pull: Pull) -> str:
    run_git(pull.repo, "commit", "-q", "--amend", "-m", "reworded")
    pull.stamp()
    return pull.head


BLOCKER = {"id": "B1", "severity": "blocker", "outcome": "parked"}
FIXED = BLOCKER | {"outcome": "fixed"}


def test_an_open_finding_outlives_an_amend_made_before_any_proof_was_written(pull):
    pull.review(findings=[BLOCKER])
    amended(pull)
    pull.review(round=2)
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


def test_without_a_branch_there_is_no_history_of_it_to_read(pull):
    run_git(pull.repo, "switch", "-q", "--detach")
    pull.review()
    pull.stamp()
    assert run(pull) == 0


def test_a_fix_for_a_finding_on_a_rewritten_commit_settles_it_and_needs_a_short_round(pull):
    found_on = pull.head
    pull.review(findings=[BLOCKER])
    reread = amended(pull)
    pull.review(round=2)
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.stamp()
    pull.review(found_on, "--rewritten", findings=[FIXED | {"commits": [fixed]}])
    assert run(pull) == 1
    assert pull.later == []
    pull.review(base=reread, round=3)
    assert run(pull) == 0


def test_a_finding_whose_commit_and_fix_were_both_rewritten_is_open_again(pull):
    reviewed = pull.head
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.review(reviewed, findings=[BLOCKER | {"outcome": "fixed", "commits": [fixed]}])
    run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    amended(pull)
    pull.review(round=2)
    assert run(pull) == 1


def test_a_commit_rewritten_after_a_review_needs_only_a_short_round(pull, capsys):
    first = pull.head
    pull.review()
    pull.commit({"second.py": "print('second')\n"})
    pull.review(base=first, round=2, findings=[BLOCKER])
    last = amended(pull)
    assert run(pull) == 1
    assert (
        f"Not reviewed: {last[:7]}. Run compost:review for a short round from {first[:7]}." in capsys.readouterr().out
    )


def test_a_finding_is_open_again_once_its_fix_left_the_branch(pull, capsys):
    reviewed = pull.head
    pull.stamp()
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix S1")
    pull.review(reviewed, findings=[{"id": "S1", "severity": "major", "outcome": "fixed", "commits": [fixed]}])
    pull.stamp()
    assert run(pull) == 0
    run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    assert run(pull) == 1
    assert "Not ready: review has 1 open finding" in capsys.readouterr().out


@pytest.mark.parametrize("dropped", [False, True], ids=["both-there", "one-dropped"])
def test_a_finding_two_commits_fixed_is_open_again_once_either_left_the_branch(pull, dropped):
    reviewed = pull.head
    halves = [pull.commit({f"half{n}.py": f"print({n})\n"}, f"fix half {n}") for n in (1, 2)]
    pull.review(reviewed, findings=[FIXED | {"commits": halves}])
    pull.stamp()
    assert run(pull) == 0
    if dropped:
        run_git(pull.repo, "reset", "-q", "--hard", halves[0])
        pull.stamp()
    assert run(pull) == int(dropped)


@pytest.mark.parametrize("rewrite", [("commit", "--amend"), ("rebase", "origin/main")], ids=["amend", "rebase"])
def test_a_stamp_git_copied_to_a_rewritten_commit_verifies_nothing(pull, capsys, rewrite):
    """git does that by itself where `notes.rewriteRef` is set."""
    run_git(pull.repo, "config", "notes.rewriteRef", "refs/notes/compost-*")
    pull.stamp()
    pull.review()
    was = pull.head
    pull.move_main({"unverified.py": "print('unverified')\n"})
    run_git(pull.repo, "-c", "core.editor=true", *rewrite, *(["-m", "said better"] if "--amend" in rewrite else []))
    assert pull.head != was
    assert git_notes.read(pull.repo, "compost-verify", "HEAD")
    pull.review(round=2)
    assert run(pull) == 1
    assert f"No verify stamp on {pull.head[:7]}" in capsys.readouterr().out
    pull.stamp()
    assert run(pull) == 0


def test_the_answer_is_the_same_from_any_folder_of_the_repo(pull, monkeypatch):
    pull.commit({"docs/a.md": "a\n", "app/__init__.py": '__version__ = "1.0.0"\n'})
    pull.review()
    monkeypatch.chdir(pull.repo / "docs")
    pull.commit({"CHANGELOG.md": "# 1.1.0\n"}, "bump")
    pull.stamp()
    assert run(pull) == 0
    (pull.repo / "app/__init__.py").chmod(0o755)
    pull.commit({"app/__init__.py": '__version__ = "1.1.0"\n'}, "bump and more")
    pull.stamp()
    assert run(pull) == 1


def test_a_review_of_commits_the_branch_no_longer_has_is_not_carried(pull, capsys):
    pull.review()
    pull.stamp()
    assert run(pull) == 0
    run_git(pull.repo, "reset", "-q", "--hard", "origin/main")
    pull.commit({"export.py": "print('rewritten')\n"})
    pull.stamp()
    assert run(pull) == 1
    assert "No review on record" in capsys.readouterr().out


def test_a_damaged_block_is_replaced_from_the_records(pull):
    pull.body.write_text("Adds export.\n<!-- compost-proof 1 {cut\n")
    pull.review()
    pull.stamp()
    assert run(pull, command="check") == 1
    assert run(pull) == 0
    assert run(pull, command="check") == 0


@pytest.mark.parametrize(
    ("argv", "problem"),
    [
        (["--target", "origin/nowhere"], "origin/nowhere is not a commit"),
    ],
)
def test_what_git_cannot_find_is_an_error_and_changes_nothing(pull, capsys, argv, problem):
    before = pull.body.read_text()
    assert run(pull, *argv) == 2
    assert problem in capsys.readouterr().err
    assert pull.body.read_text() == before


def test_a_git_that_cannot_redo_a_merge_is_an_error(pull):
    branch = ready.Branch(pull.repo, pull.head, "origin/main")
    missing = ready.Commit(pull.head, ("0" * 40, run_git(pull.repo, "rev-parse", "origin/main")))
    with pytest.raises(git_notes.GitError, match=f"could not redo the merge {pull.head[:7]}"):
        ready.merges_the_target(branch, missing)


def test_ac12_check_and_the_job_give_one_answer(pull):
    pull.review()
    pull.stamp()
    run(pull)
    assert judge(Facts(pull.head, False, pull.body.read_text(), ready_commits(pull))).state is State.PROVEN
    assert run(pull, command="check") == 0


def test_a_fix_amended_into_the_commit_it_fixes_still_needs_a_round(pull, capsys):
    """What `--rewritten` closes is the finding. The commit holds code no round has read."""
    first = pull.head
    pull.review()
    pull.commit({"second.py": "print('second')\n"})
    found_on = pull.head
    pull.review(base=first, round=2, findings=[BLOCKER])
    (pull.repo / "unread.py").write_text("print('unread')\n")
    run_git(pull.repo, "add", "unread.py")
    last = amended(pull)
    pull.review(found_on, "--rewritten", base=first, round=2, findings=[FIXED | {"commits": [last]}])
    assert run(pull) == 1
    assert f"Not ready: not reviewed: {last[:7]}" in capsys.readouterr().out


@pytest.mark.parametrize("how", ["squash", "merge"])
def test_a_branch_started_again_after_its_merge_forgets_the_first_pull_request(pull, how):
    pull.review(findings=[BLOCKER])
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "--detach", "origin/main")
    run_git(pull.repo, "merge", "-q", *(["--squash"] if how == "squash" else ["--no-ff", "--no-edit"]), branch)
    if how == "squash":
        run_git(pull.repo, "commit", "-qm", "the first pull request (#1)")
    run_git(pull.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    run_git(pull.repo, "switch", "-q", "-C", branch, "origin/main")
    pull.commit({"next.py": "print('next')\n"})
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"))
    pull.stamp()
    assert run(pull) == 0
    assert [one.head for one in pull.proof.rounds] == [pull.head]


def squash_merge(pull: Pull, work: str) -> None:
    """Lands `work` on origin's main as one commit, as GitHub's squash does."""
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "--detach", "origin/main")
    run_git(pull.repo, "merge", "-q", "--squash", work)
    run_git(pull.repo, "commit", "-qm", "squashed (#1)")
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    run_git(pull.repo, "switch", "-q", branch)


def start_again(pull: Pull) -> None:
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "-C", branch, "origin/main")
    pull.commit({"next.py": "print('next')\n"})
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"))
    pull.stamp()


def test_a_merged_pull_request_is_forgotten_though_main_has_changed_the_same_lines_since(pull):
    found_on = pull.commit({"plugin.json": MANIFEST % "1.1.0"}, "bump")
    pull.review(findings=[BLOCKER])
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.review(found_on, findings=[FIXED | {"commits": [fixed]}])
    squash_merge(pull, pull.head)
    pull.move_main({"plugin.json": MANIFEST % "1.2.0"})
    start_again(pull)
    assert run(pull) == 0
    assert [one.head for one in pull.proof.rounds] == [pull.head]


@pytest.mark.parametrize("then", ["other.py", "export.py"])
def test_a_merged_pull_requests_finding_is_settled_when_its_fix_can_be_seen_in_main(pull, capsys, then):
    """When later work wrote over the fix before the merge, nothing in main shows it, so it is asked about once."""
    found_on = pull.head
    pull.review(findings=[BLOCKER])
    (pull.repo / "export.py").write_text("print('b')\n")
    run_git(pull.repo, "add", ".")
    fixed = amended(pull)
    pull.review(found_on, "--rewritten", findings=[FIXED | {"commits": [fixed]}])
    pull.commit({then: "print('c')\n"}, "more")
    squash_merge(pull, pull.head)
    start_again(pull)
    if then == "export.py":
        assert run(pull) == 1
        assert "If its fix was merged, name the commit that merged it." in capsys.readouterr().out
        landed = run_git(pull.repo, "rev-parse", "origin/main")
        pull.review(found_on, "--rewritten", findings=[FIXED | {"commits": [landed]}])
    assert run(pull) == 0
    assert pull.proof.rounds[-1].head == pull.head
    assert not any(one.blocking for one in pull.proof.rounds)


def test_what_was_open_when_it_merged_is_no_longer_this_pull_requests(pull):
    pull.review(findings=[BLOCKER])
    assert run(pull) == 1
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    run_git(pull.repo, "reset", "-q", "--hard", pull.base)
    pull.commit({"next.py": "print('next')\n"})
    pull.review()
    pull.stamp()
    assert run(pull) == 0
    assert [one.head for one in pull.proof.rounds] == [pull.head]


def test_a_merged_fix_settles_its_finding_once_the_branch_takes_main_in(pull):
    found_on = pull.head
    pull.review(findings=[BLOCKER])
    (pull.repo / "export.py").write_text("print('b')\n")
    run_git(pull.repo, "add", ".")
    fixed = amended(pull)
    pull.review(found_on, "--rewritten", findings=[FIXED | {"commits": [fixed]}])
    run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    run_git(pull.repo, "reset", "-q", "--hard", pull.base)
    pull.commit({"next.py": "print('next')\n"})
    pull.review()
    pull.stamp()
    assert run(pull) == 1
    merge(pull)
    pull.stamp()
    assert run(pull) == 0


@pytest.mark.parametrize(("first", "last"), [("parked", "fixed"), ("fixed", "parked")])
def test_the_answer_recorded_last_holds_whichever_branch_it_was_recorded_on(pull, first, last):
    branch, reviewed = run_git(pull.repo, "branch", "--show-current"), pull.head
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    answers = {"parked": BLOCKER, "fixed": FIXED | {"commits": [fixed]}}
    pull.review(reviewed, findings=[answers[first]])
    pull.commit({"more.py": "print('more')\n"})
    pull.review(base=reviewed, round=2)
    run_git(pull.repo, "switch", "-q", "-c", "other")
    pull.commit({"other.py": "print('other')\n"})
    pull.review(reviewed, findings=[answers[last]])
    run_git(pull.repo, "switch", "-q", branch)
    pull.stamp()
    assert run(pull) == int(last == "parked")


@pytest.mark.parametrize(
    ("comment", "answer"), [("https://linear.app/x/issue/OLI-2", 0), ("https://linear.app/x/issue/OLI-1", 2)]
)
def test_a_record_that_does_not_read_stops_only_the_branch_it_is_about(pull, comment, answer):
    pull.review()
    elsewhere = {"rounds": [{"comment": comment, "round": "one"}]}
    git_notes.write(pull.repo, "compost-review", "origin/main", elsewhere)
    pull.stamp()
    assert run(pull) == answer


def test_a_note_whose_commit_git_has_cleaned_away_stops_nothing(pull):
    pull.review()
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "-c", "gone")
    gone = pull.commit({"gone.py": "print('gone')\n"})
    pull.review()
    run_git(pull.repo, "switch", "-q", branch)
    run_git(pull.repo, "branch", "-q", "-D", "gone")
    run_git(pull.repo, "reflog", "expire", "--expire=now", "--all")
    run_git(pull.repo, "gc", "-q", "--prune=now")
    assert gone in run_git(pull.repo, "notes", "--ref=compost-review", "list")
    pull.stamp()
    assert run(pull) == 0


def test_a_finding_stays_open_when_another_part_of_the_work_merged_alone(pull):
    pull.commit({"docs.md": "docs\n"})
    squash(pull, "origin/main")
    pull.review(findings=[BLOCKER])
    run_git(pull.repo, "reset", "-q", "origin/main")
    run_git(pull.repo, "add", "docs.md")
    run_git(pull.repo, "commit", "-qm", "docs")
    docs = pull.head
    run_git(pull.repo, "add", ".")
    run_git(pull.repo, "commit", "-qm", "export")
    squash_merge(pull, docs)
    run_git(pull.repo, "rebase", "-q", "origin/main")
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"), round=2)
    pull.stamp()
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


@pytest.mark.parametrize("again", ["reset", "cherry-pick", "cherry-pick-and-more"])
def test_a_fix_undone_before_the_rest_merged_does_not_settle_the_code_brought_back(pull, again):
    """What merged holds neither the code nor its fix, though the last commit merged was built on both."""
    reviewed = pull.commit({"notes.txt": "first\n"})
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.review(reviewed, findings=[FIXED | {"commits": [fixed]}])
    run_git(pull.repo, "rm", "-q", "export.py", "notes.txt")
    pull.commit({"other.py": "print('other')\n"}, "only this")
    squash_merge(pull, pull.head)
    if again == "reset":
        run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    else:
        run_git(pull.repo, "reset", "-q", "--hard", "origin/main")
        run_git(pull.repo, "cherry-pick", f"{pull.base}..{reviewed}")
        if again == "cherry-pick-and-more":
            pull.commit({"notes.txt": "changed\n"})
        pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"), round=2)
    pull.stamp()
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


@pytest.mark.parametrize("how", ["merge", "squash", "undone"])
def test_a_fix_the_branch_lost_counts_again_once_it_comes_back_from_main(pull, how):
    reviewed = pull.head
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.review(reviewed, findings=[FIXED | {"commits": [fixed]}])
    pull.stamp()
    assert run(pull) == 0
    if how == "merge":
        run_git(pull.repo, "push", "-q", "origin", "HEAD:main")
    else:
        squash_merge(pull, fixed)
    run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    if how == "undone":
        pull.move_main({"export.py": "print('a')\n"})
    pull.commit({"more.py": "print('more')\n"})
    pull.review(base=reviewed, round=2)
    pull.stamp()
    assert run(pull) == 1
    run_git(pull.repo, "merge", "-q", "--no-edit", "-X", "theirs", "origin/main")
    pull.review(round=3)
    pull.stamp()
    assert run(pull) == int(how == "undone")


def test_a_fix_still_here_counts_when_later_work_writes_over_it(pull):
    reviewed = pull.head
    fixed = pull.commit({"export.py": "print('b')\n"}, "fix B1")
    pull.review(reviewed, findings=[FIXED | {"commits": [fixed]}])
    pull.commit({"export.py": "print('c')\n"})
    pull.review(base=fixed, round=2)
    pull.stamp()
    assert run(pull) == 0


def test_a_fix_that_only_undid_the_code_is_lost_with_its_commit(pull):
    """Main never had the code, so main seems to have the fix."""
    reviewed = pull.head
    run_git(pull.repo, "revert", "--no-edit", "HEAD")
    pull.review(reviewed, findings=[FIXED | {"commits": [pull.head]}])
    pull.stamp()
    assert run(pull) == 0
    run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    pull.stamp()
    assert run(pull) == 1


def test_a_fix_that_undid_part_of_a_commit_is_not_in_main_because_the_rest_is(pull):
    base = pull.base
    reviewed = pull.commit({"notes.txt": "notes\n"})
    run_git(pull.repo, "rm", "-q", "export.py")
    fixed = pull.commit({}, "fix B1")
    pull.review(reviewed, findings=[FIXED | {"commits": [fixed]}])
    pull.move_main({"notes.txt": "notes\n"})
    run_git(pull.repo, "reset", "-q", "--hard", "origin/main")
    run_git(pull.repo, "cherry-pick", f"{base}..{reviewed}~1")
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"), round=2)
    pull.stamp()
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


def test_a_refuted_finding_needs_no_commit(pull):
    reviewed = pull.head
    tried = pull.commit({"export.py": "print('b')\n"}, "try")
    pull.review(reviewed, findings=[BLOCKER | {"outcome": "refuted", "commits": [tried]}])
    run_git(pull.repo, "reset", "-q", "--hard", reviewed)
    pull.stamp()
    pull.review(round=2)
    assert run(pull) == 0


@pytest.mark.parametrize("found_in", ["merged", "left"])
def test_of_a_lane_that_merged_in_part_only_the_rest_keeps_its_finding(pull, found_in):
    """The branch took the lane in whole, so it never pointed at the part that merged."""
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "-c", "lane", "origin/main")
    merged = pull.commit({"merged.py": "print('merged')\n"})
    if found_in == "merged":
        pull.review(findings=[BLOCKER])
    left = pull.commit({"left.py": "print('left')\n"})
    if found_in == "left":
        pull.review(base=merged, findings=[BLOCKER])
    run_git(pull.repo, "switch", "-q", branch)
    run_git(pull.repo, "reset", "-q", "--hard", "lane")
    squash_merge(pull, merged)
    run_git(pull.repo, "reset", "-q", "--hard", "origin/main")
    run_git(pull.repo, "cherry-pick", left)
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"), round=2)
    pull.stamp()
    assert run(pull) == int(found_in == "left")


def test_a_commit_beside_what_a_round_read_is_no_fix_of_what_it_found(pull):
    branch, reviewed = run_git(pull.repo, "branch", "--show-current"), pull.head
    run_git(pull.repo, "switch", "-q", "-c", "beside", "origin/main")
    beside = pull.commit({"beside.py": "print('beside')\n"})
    run_git(pull.repo, "switch", "-q", branch)
    run_git(pull.repo, "merge", "-q", "--no-edit", "beside")
    pull.review(reviewed, "--rewritten", findings=[FIXED | {"commits": [beside]}])
    pull.stamp()
    assert run(pull) == 1
    assert pull.later == []


def test_work_undone_again_has_not_landed(pull):
    """The target holds all of a branch that changes nothing, so that alone can't end what the branch remembers."""
    pull.review(findings=[BLOCKER])
    run_git(pull.repo, "revert", "--no-edit", "HEAD")
    run_git(pull.repo, "reset", "-q", "--hard", "origin/main")
    pull.commit({"export.py": "print('a')\n"}, "again")
    pull.review(round=2)
    pull.stamp()
    assert run(pull) == 1


def test_an_older_part_reviewed_later_does_not_clear_a_fix_amended_into_the_newer(pull):
    first = pull.head
    found_on = pull.commit({"second.py": "print('second')\n"})
    pull.review(base=first, findings=[BLOCKER])
    pull.review(first, round=2)
    (pull.repo / "unread.py").write_text("print('unread')\n")
    run_git(pull.repo, "add", "unread.py")
    last = amended(pull)
    pull.review(found_on, "--rewritten", base=first, findings=[FIXED | {"commits": [last]}])
    assert run(pull) == 1
    assert pull.later == []


def squash(pull: Pull, onto: str) -> None:
    run_git(pull.repo, "reset", "-q", "--soft", onto)
    run_git(pull.repo, "commit", "-qm", "squashed")


def merge_then_squash(pull: Pull, onto: str) -> None:
    run_git(pull.repo, "merge", "-q", "--no-edit", onto)
    squash(pull, onto)


def rebase_then_squash(pull: Pull, onto: str) -> None:
    run_git(pull.repo, "rebase", "-q", onto)
    squash(pull, onto)


def pick_onto(pull: Pull, onto: str) -> None:
    work = pull.head
    run_git(pull.repo, "reset", "-q", "--hard", onto)
    run_git(pull.repo, "cherry-pick", work)


@pytest.mark.parametrize("moved", [False, True], ids=["same-main", "newer-main"])
@pytest.mark.parametrize("rewrite", [merge_then_squash, rebase_then_squash, pick_onto])
def test_a_branch_made_again_on_main_keeps_what_was_open(pull, rewrite, moved):
    pull.review(findings=[BLOCKER])
    pull.commit({"more.py": "print('more')\n"})
    squash(pull, "origin/main")
    if moved:
        pull.move_main({"other.py": "print('other')\n"})
    rewrite(pull, "origin/main")
    pull.review(base=run_git(pull.repo, "rev-parse", "origin/main"), round=2)
    pull.stamp()
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


def test_a_finding_inside_a_lane_taken_in_whole_outlives_a_squash(pull):
    """The branch only ever pointed at the lane's end, and the finding is on a commit before it."""
    branch = run_git(pull.repo, "branch", "--show-current")
    run_git(pull.repo, "switch", "-q", "-c", "lane")
    pull.commit({"found.py": "print('found')\n"})
    pull.review(findings=[BLOCKER])
    pull.commit({"next.py": "print('next')\n"})
    run_git(pull.repo, "switch", "-q", branch)
    run_git(pull.repo, "merge", "-q", "--ff-only", "lane")
    squash(pull, "origin/main")
    pull.review(round=2)
    pull.stamp()
    assert run(pull) == 1
    assert [one.id for held in pull.proof.rounds for one in held.blocking] == ["B1"]


def test_a_git_that_shows_signatures_changes_nothing(pull, tmp_path):
    header, message = run_git(pull.repo, "cat-file", "commit", "HEAD").split("\n\n", 1)
    signed = tmp_path / "signed"
    signed.write_text(f"{header}\ngpgsig -----BEGIN SSH SIGNATURE-----\n -----END SSH SIGNATURE-----\n\n{message}\n")
    run_git(pull.repo, "reset", "-q", "--hard", run_git(pull.repo, "hash-object", "-t", "commit", "-w", str(signed)))
    run_git(pull.repo, "config", "log.showSignature", "true")
    pull.review()
    pull.stamp()
    assert run(pull) == 0
