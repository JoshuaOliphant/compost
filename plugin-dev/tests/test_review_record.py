# ABOUTME: Tests review_record.py, the record a review round leaves as a git note under refs/notes/compost-review, against a
# ABOUTME: real repo: what it refuses, that a short SHA is spelled out, and how a later round carries the earlier ones on.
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
    assert capsys.readouterr().out == f"Recorded round 1, which covers {base[:7]}..{head[:7]}.\n"

    held = review_log.read(repo, "HEAD")
    assert held is not None
    assert (held.base, held.head, held.axes, held.built_in) == (base, head, axes, "ran")
    assert held.findings == (Finding("S1", "major", "fixed", (fixed,)), Finding("P1", "major", "parked"))
    assert review_log.read(repo, head) is None

    review_record.main(["show", "HEAD"])
    assert json.loads(capsys.readouterr().out)["time"].endswith("+00:00")
    review_record.main(["show", base])
    assert capsys.readouterr().out == "none\n"


def test_a_later_round_carries_the_earlier_ones_base_and_findings_on(repo):
    base, first, second = history(repo)
    write(record(base, second, findings=[found("1-S1", "open"), found("1-S2", "refuted")]))
    third = commit(repo, {"file.txt": "v4\n"}, "fix")
    write(record(second, third, round=2, findings=[found("1-S1", "fixed", third), found("2-B1", "open")]))
    held = review_log.read(repo, "HEAD")
    assert held is not None
    assert (held.base, held.head, held.round) == (base, third, 2)
    assert [(one.id, one.outcome) for one in held.findings] == [
        ("1-S2", "refuted"),
        ("1-S1", "fixed"),
        ("2-B1", "open"),
    ]
    assert first not in {held.base, held.head}


def test_a_round_that_began_somewhere_else_carries_nothing(repo):
    base, first, second = history(repo)
    write(record(base, first, findings=[found("1", "open")]))
    third = commit(repo, {"file.txt": "v4\n"}, "more")
    write(record(second, third, round=2))
    held = review_log.read(repo, "HEAD")
    assert held is not None
    assert (held.base, held.findings) == (second, ())


def test_rounds_come_newest_first_and_a_note_that_is_no_record_is_passed_over(repo):
    base, first, second = history(repo)
    write(record(base, second))
    review_record.git_notes.write(repo, "compost-review", first, {"base": base})
    third = commit(repo, {"file.txt": "v4\n"}, "more")
    write(record(second, third, round=2))
    assert [one.round for one in review_log.rounds(repo, "HEAD", base)] == [2, 1]


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        (lambda shas: {"round": 0}, "round must be"),
        (lambda shas: {"base": "nowhere"}, "nowhere is not a commit"),
        (lambda shas: {"base": None}, "base must be a full commit SHA"),
        (lambda shas: {"findings": "none"}, "findings must be a list"),
        (lambda shas: {"findings": [found("1", "fixed") | {"commits": "abc"}]}, "commits must be a list"),
        (lambda shas: {"findings": [found("1", "fixed", "nowhere")]}, "nowhere is not a commit"),
        (lambda shas: {"base": shas[2], "head": shas[1]}, "base must come before head"),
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
    assert review_log.read(repo, "HEAD") is None


def test_ac9_a_record_that_is_no_json_object_is_refused(repo, capsys):
    assert review_record.main(["write", "--json", "[1]"]) == 2
    assert "one JSON object" in capsys.readouterr().err
