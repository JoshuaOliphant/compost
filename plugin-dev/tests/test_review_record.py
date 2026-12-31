# ABOUTME: Tests review_record.py, the record a review round leaves as a git note under refs/notes/compost-review, against a
# ABOUTME: real repo: what it refuses, that a short SHA is spelled out, and that a commit keeps every round.
import json

import pytest
import review_log
import review_record
from conftest import commit, run_git
from ready_rule import Finding

AXES = {"Standards": "completed", "Spec": "completed"}


@pytest.fixture
def repo(work_repo, monkeypatch):
    monkeypatch.chdir(work_repo)
    return work_repo


def record(base: str, head: str, **changed) -> dict:
    return {
        "base": base,
        "head": head,
        "round": 1,
        "path": "workflow",
        "axes": AXES,
        "built_in": "ran",
        "findings": [],
        "comment": "https://linear.app/x/issue/OLI-1",
    } | changed


def found(name: str, outcome: str, *commits: str, severity="major") -> dict:
    return {"id": name, "severity": severity, "outcome": outcome, "commits": list(commits)}


def write(data: dict) -> int:
    return review_record.main(["write", "--json", json.dumps(data)])


def history(repo) -> list[str]:
    return run_git(repo, "rev-list", "--reverse", "HEAD").split()


def test_ac9_a_round_is_recorded_on_the_commit_it_ended_on_with_its_short_shas_spelled_out(repo, capsys):
    base, head, fixed = history(repo)
    axes = AXES | {"Spec": "skipped: no spec found"}
    data = record(base[:8], head[:8], axes=axes, findings=[found("S1", "fixed", fixed[:8]), found("P1", "parked")])
    assert write(data) == 0
    assert capsys.readouterr().out == f"Recorded round 1, which read {base[:7]}..{head[:7]}.\n"

    (held,) = review_log.rounds(repo, [head, fixed])
    assert (held.base, held.head, held.axes, held.built_in) == (base, head, axes, "ran")
    assert held.findings == (Finding("S1", "major", "fixed", (fixed,)), Finding("P1", "major", "parked"))

    assert review_record.main(["show", "HEAD"]) == 0
    assert json.loads(capsys.readouterr().out)["base"] == base
    review_record.main(["show", base])
    assert capsys.readouterr().out == "none\n"


def test_a_commit_keeps_every_round_that_ended_on_it_in_order(repo):
    base, first, second = history(repo)
    write(record(base, first, findings=[found("A1", "open")]))
    write(record(first, second, findings=[found("B1", "open")]))
    write(record(base, first, findings=[found("A1", "parked")]))
    held = review_log.rounds(repo, [second])
    assert [(one.base, one.head, one.findings[0].outcome) for one in held] == [
        (base, first, "open"),
        (first, second, "open"),
        (base, first, "parked"),
    ]


@pytest.mark.parametrize("note", [{"base": "abc"}, {"rounds": "none"}])
def test_a_note_that_holds_no_rounds_is_passed_over(repo, note):
    review_record.git_notes.write(repo, "compost-review", "HEAD", note)
    assert review_log.read(repo, "HEAD") == []


def test_an_issue_landed_by_a_merge_is_recorded_from_the_merges_two_parents(repo):
    """As compost:implement gives them. The second lane's first parent holds the first lane, and isn't in its history."""
    fork = history(repo)[-1]
    for lane in ("a", "b"):
        run_git(repo, "switch", "-q", "-c", lane, fork)
        commit(repo, {f"{lane}.txt": "x\n"}, lane)
        run_git(repo, "switch", "-q", "main")
        run_git(repo, "merge", "-q", "--no-ff", "-m", f"land {lane}", lane)
        assert write(record("HEAD^1", "HEAD^2")) == 0


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        (lambda shas: {"round": 0}, "round must be"),
        (lambda shas: {"base": "nowhere"}, "nowhere is not a commit"),
        (lambda shas: {"base": None}, "base must be a full commit SHA"),
        (lambda shas: {"findings": "none"}, "findings must be a list"),
        (lambda shas: {"findings": ["none"]}, "findings must be a list"),
        (lambda shas: {"findings": [found("1", "fixed") | {"commits": "abc"}]}, "commits must be a list"),
        (lambda shas: {"findings": [found("1", "fixed", "nowhere")]}, "nowhere is not a commit"),
        (lambda shas: {"base": shas[2], "head": shas[1]}, "the round read nothing"),
        (lambda shas: {"base": shas[3]}, "for a whole branch it is the merge-base"),
        (lambda shas: {"head": shas[3]}, "record the round on the commit it ended on"),
        (lambda shas: {"findings": [found("1", "fixed", shas[3])]}, "record the round on the commit it ended on"),
    ],
)
def test_ac9_a_record_that_is_not_whole_or_not_about_this_branch_is_refused(repo, capsys, changed, problem):
    shas = history(repo)
    run_git(repo, "switch", "-q", "-c", "other")
    shas.append(commit(repo, {"file.txt": "other\n"}, "elsewhere"))
    run_git(repo, "switch", "-q", "main")
    assert write(record(shas[0], shas[1]) | changed(shas)) == 2
    assert problem in capsys.readouterr().err
    assert review_log.read(repo, "HEAD") == []


def test_ac9_a_record_that_is_no_json_object_is_refused(repo, capsys):
    assert review_record.main(["write", "--json", "[1]"]) == 2
    assert "one JSON object" in capsys.readouterr().err
