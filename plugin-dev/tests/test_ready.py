# ABOUTME: Tests ready.py's command line in real throwaway repos: the proof block it writes from verify's stamp and review's
# ABOUTME: record, what it names when one is missing, and which commits after a review it accounts for.
import json
from pathlib import Path

import git_notes
import pytest
import ready
import review_record
from conftest import commit, run_git
from ready_rule import Facts, Kind, State, judge, parse

AXES = {"Standards": "completed", "Spec": "completed"}
STAMP = {"gates": "6/6", "ac": "3/3", "mutants": "9/9", "rung": "ran"}
MANIFEST = '{\n  "name": "app",\n  "version": "%s"\n}\n'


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
        git_notes.write(self.repo, "compost-verify", "HEAD", STAMP | changed)

    def review(self, head: str | None = None, **changed) -> None:
        data = {
            "base": self.base,
            "head": head or self.head,
            "round": 1,
            "path": "workflow",
            "axes": AXES,
            "built_in": "ran",
            "comment": "https://linear.app/x/issue/OLI-1",
        } | changed
        assert review_record.main(["write", "--json", json.dumps(data)]) == 0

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
        return [(one.commit, one.kind, one.finding) for one in self.proof.review.after]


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
    verify, review = pull.proof.verify, pull.proof.review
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


def test_ac7_an_incomplete_review_writes_no_line(pull, capsys):
    pull.stamp()
    pull.review(axes=AXES | {"Spec": "failed: the issue could not be read"})
    assert run(pull) == 1
    assert "The last review is incomplete on Spec: run compost:review" in capsys.readouterr().out
    assert pull.proof.review is None
    assert pull.proof.verify.commit == pull.head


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
    assert {one.id: one.outcome for one in pull.proof.review.findings} == {"S1": "fixed", "S2": "parked"}
    assert pull.proof.review.earlier == ()


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"plugin.json": MANIFEST % "1.1.0", "CHANGELOG.md": "# 1.1.0\n\n# 1.0.0\n"}, id="both"),
        pytest.param({"docs/changelog.md": "# 1.1.0\n"}, id="a-new-changelog"),
        pytest.param({"app/__init__.py": '__version__ = "1.1.0"\n'}, id="a-python-version"),
    ],
)
def test_ac10_a_version_and_changelog_commit_still_counts(pull, files):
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
    ],
)
def test_ac10_any_other_commit_needs_a_short_round(pull, capsys, files):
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


def test_ac10_a_merge_with_any_other_conflict_settled_by_hand_needs_a_short_round(pull):
    pull.review()
    pull.move_main({"export.py": "print('theirs')\n"})
    merge(pull, {"export.py": "print('both')\n"})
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
    review = pull.proof.review
    assert (review.head, [one.id for one in review.findings]) == (second, ["B1", "A1"])
    assert [(one.base, one.head) for one in review.earlier] == [(pull.base, first)]
    assert f"  - Before it, a round read up to {first[:7]}. [Its comment](https://x/A)." in pull.body.read_text()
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
        f"not reviewed: {first[:7]}"
    )
    pull.review(first)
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
    assert (pull.proof.review.head, pull.later) == (reviewed, [(bumped, Kind.VERSION, "")])

    pull.stamp(ac="4/4")
    assert run(pull) == 0
    assert (pull.proof.verify.commit, pull.proof.verify.ac) == (bumped, "4/4")


@pytest.mark.parametrize("carried_is_newer", [True, False])
def test_the_newer_of_the_local_review_and_the_one_on_the_pull_request_is_used(pull, tmp_path, carried_is_newer):
    """One session reviews and writes the proof, another reviews later in its own clone. Neither sees the other's notes."""
    first = pull.head
    pull.review()
    second = pull.commit({"export.py": "print('b')\n"})
    run_git(pull.repo, "push", "-q", "origin", "export")
    elsewhere = tmp_path / "elsewhere"
    identified_clone(tmp_path / "origin.git", elsewhere)
    run_git(elsewhere, "switch", "-q", "export")
    here = pull.repo
    pull.enter(elsewhere if carried_is_newer else here)
    pull.review(second if carried_is_newer else first, round=2)
    pull.stamp()
    run(pull)
    pull.enter(here if carried_is_newer else elsewhere)
    pull.stamp()
    if not carried_is_newer:
        pull.review(second, round=3)
    assert run(pull) == 0
    assert (pull.proof.review.head, pull.proof.review.round) == (second, 2 if carried_is_newer else 3)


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
