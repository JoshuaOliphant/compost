# ABOUTME: Tests the review Jev tools' gathering (canon openings, change summaries, numbered lines) and
# ABOUTME: their decisions at each threshold's edge: canon picks and located lines.
import asyncio

import pytest
from conftest import StubJev, choice, commit, noul, run_git
from jevtools import core, review
from jevtools.registry import BadInput

EXPORT_V1 = "".join(f"line {n}\n" for n in range(1, 21))
EXPORT_V2 = EXPORT_V1.replace("line 15\n", "line 15 changed\n")


@pytest.fixture
def repo(tmp_path):
    run_git(tmp_path, "init", "-q", "-b", "main")
    run_git(tmp_path, "config", "user.email", "t@example.com")
    run_git(tmp_path, "config", "user.name", "Tester")
    base = commit(tmp_path, {"app/export.py": EXPORT_V1, "app/old.py": "old\n"}, "first")
    run_git(tmp_path, "rm", "-q", "app/old.py")
    head = commit(tmp_path, {"app/export.py": EXPORT_V2, "app/cache.py": "STATE = {}\n"}, "add a cache")
    return {"path": tmp_path, "base": base, "head": head}


def test_essay_heads_reads_each_title_and_opening_paragraph_but_not_the_readme():
    heads = review.essay_heads(review.CANON)
    assert "README" not in heads
    assert heads["deep-modules"]["title"] == "Deep modules"
    assert heads["deep-modules"]["opening"].startswith("A deep module puts a lot of behavior behind a small interface.")
    assert "\n" not in heads["deep-modules"]["opening"]


def test_gather_change_takes_a_summary_or_summarizes_the_range(repo, tmp_path_factory):
    assert review.gather_change({"summary": "rename"})["change"] == "rename"
    summarized = review.gather_change({"repo": str(repo["path"]), "base": repo["base"], "head": repo["head"]})
    assert summarized["change"].startswith("add a cache")
    assert "+STATE = {}" in summarized["change"]
    with pytest.raises(BadInput, match="needs `summary` or `base`"):
        review.gather_change({})
    with pytest.raises(BadInput, match="git log .* failed"):
        review.gather_change({"repo": str(repo["path"]), "base": "no-such-ref"})
    with pytest.raises(BadInput, match="no canon essays"):
        review.gather_change({"summary": "s", "canon": str(tmp_path_factory.mktemp("empty"))})


def picking(probabilities: dict[str, float]):
    def answer(tool, state, questions):
        return {"essay": {"type": "choice", "probabilities": probabilities, "confidence": 0.5}}

    return answer


def test_canon_pick_keeps_at_most_three_essays_at_or_above_the_threshold_and_never_none():
    essays = {stem: {"title": stem.title(), "opening": "o"} for stem in ["a", "b", "c", "d", "e"]}
    at, under = review.CANON_PICK, review.CANON_PICK - 0.01
    jev = StubJev(picking({"a": 0.3, "none": 0.25, "b": at, "c": 0.2, "d": 0.21, "e": under}))
    result = asyncio.run(review.canon_pick(jev, {"change": "c", "essays": essays}))
    assert [pick["essay"] for pick in result["essays"]] == ["a.md", "d.md", "c.md"]
    assert result["essays"][0] == {"essay": "a.md", "title": "A", "probability": 0.3}
    assert result["probabilities"]["e"] == round(under, 3)
    assert jev.calls[0][1] == {"change": "c"}
    assert jev.calls[0][2]["essay"].criteria["b"] == "B: o"

    quiet = StubJev(picking({"a": 0.05, "none": 0.8, "b": at, "c": 0.0, "d": 0.0, "e": under}))
    assert [
        pick["essay"] for pick in asyncio.run(review.canon_pick(quiet, {"change": "c", "essays": essays}))["essays"]
    ] == ["b.md"]


@pytest.fixture
def source(tmp_path):
    (tmp_path / "notes.md").write_text("".join(f"text {n}\n" for n in range(1, 8)))
    return tmp_path


def test_gather_queries_numbers_the_lines_of_a_file_or_a_range(source):
    [whole] = review.gather_queries({"repo": str(source), "claim": "c", "file": "notes.md"})["queries"]
    assert whole["lines"][0] == (1, "text 1") and len(whole["lines"]) == 7
    batch = review.gather_queries(
        {"repo": str(source), "queries": [{"claim": "c", "file": "notes.md", "start": 3, "end": 4}]}
    )
    assert batch["queries"][0]["lines"] == [(3, "text 3"), (4, "text 4")]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "needs `claim` and `file`"),
        ({"claim": "c", "file": "missing.md"}, "no such file"),
        ({"claim": "c", "file": "notes.md", "start": 9}, "no lines in 9..7"),
        ({"queries": [{"file": "notes.md"}]}, "missing claim"),
    ],
)
def test_gather_queries_rejects_bad_input(source, payload, message):
    with pytest.raises(BadInput, match=message):
        review.gather_queries({"repo": str(source), **payload})


def test_a_file_past_two_passes_must_be_narrowed_with_a_range(source, monkeypatch):
    monkeypatch.setattr(core, "CHOICE_LIMIT", 2)
    with pytest.raises(BadInput, match="too long to search"):
        review.gather_queries({"repo": str(source), "claim": "c", "file": "notes.md"})


LINES = [(number, f"text {number}") for number in range(1, 8)]


@pytest.mark.parametrize(("exists", "found"), [(review.FOUND, True), (review.FOUND - 0.01, False)])
def test_locate_picks_the_line_and_says_whether_the_file_addresses_the_claim(exists, found):
    def answer(tool, state, questions):
        return {"line": choice("L3", questions["line"].criteria, 0.7), "exists": noul(exists)}

    jev = StubJev(answer)
    result = asyncio.run(review.locate(jev, {"queries": [{"claim": "c", "file": "notes.md", "lines": LINES}]}))
    [location] = result["locations"]
    assert (location["line"], location["text"], location["probability"]) == (3, "text 3", 0.7)
    assert (location["exists"], location["found"]) == (round(exists, 3), found)
    assert [alternative["line"] for alternative in location["alternatives"]] == [1, 2]
    assert jev.calls[0][1]["document"].startswith("L1| text 1\nL2| text 2")


def test_locate_past_the_choice_limit_picks_a_window_then_a_line_in_it(monkeypatch):
    monkeypatch.setattr(core, "CHOICE_LIMIT", 3)

    def answer(tool, state, questions):
        if tool == "locate/window":
            return {"group": choice("L4-L6", questions["group"].criteria), "exists": noul(0.9)}
        assert "exists" not in questions
        return {"line": choice("L5", questions["line"].criteria)}

    jev = StubJev(answer)
    result = asyncio.run(review.locate(jev, {"queries": [{"claim": "c", "file": "notes.md", "lines": LINES}]}))
    assert list(jev.calls[0][2]["group"].criteria) == ["L1-L3", "L4-L6", "L7-L7"]
    assert jev.calls[1][1]["document"] == "L4| text 4\nL5| text 5\nL6| text 6"
    assert {key: result["locations"][0][key] for key in ("line", "exists", "found")} == {
        "line": 5,
        "exists": 0.9,
        "found": True,
    }
