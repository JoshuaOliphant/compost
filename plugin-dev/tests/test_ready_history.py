# ABOUTME: Tries the ready rule on pull requests this repo merged before it existed (OLI-757): their commits as GitHub lists
# ABOUTME: them, and the rounds their issues' comments record. A person's reading of those comments gave each answer first.
import json
from dataclasses import replace
from pathlib import Path

import pytest
from ready_rule import Commit, Facts, Proof, State, Verify, judge, put, read_review

HISTORY = json.loads((Path(__file__).parent / "ready-history.json").read_text())


def merged(number: str, verified: int = -1) -> Facts:
    """The pull request as it merged, with a verify line made up for its last commit, since none was kept."""
    held = HISTORY[number]
    commits = [Commit(sha, tuple(parents)) for sha, *parents in held["commits"]]
    review = held["review"] and read_review(held["review"])
    body = put("", Proof(Verify(commits[verified].sha, "6/6", "3/3", "ran"), review))
    return Facts(commits[-1].sha, False, body, commits)


@pytest.mark.parametrize(
    ("number", "message"),
    [
        pytest.param("96", "not reviewed: d8b8dfb and 1 more", id="96-an-extra-change-and-a-conflict-in-code"),
        pytest.param(
            "101", "proven: verify and review cover b4df021; 1 fixed after review", id="101-a-fix-and-a-merge"
        ),
        pytest.param("105", "review is incomplete on Spec", id="105-its-last-round-was-incomplete"),
        pytest.param("112", "proven: verify and review cover e03f99f", id="112-three-rounds-that-add-up"),
        pytest.param("113", "proven: verify and review cover 09fe5a9", id="113-three-rounds-that-add-up"),
        pytest.param("120", "no review on record", id="120-no-round-recorded"),
        pytest.param("122", "proven: verify and review cover 3359d9c", id="122-one-round-of-the-whole-batch"),
    ],
)
def test_ac21_the_rule_answers_as_a_reader_of_the_comments_did(number, message):
    said = judge(merged(number))
    assert said.message == message
    assert (said.state is State.PROVEN) == message.startswith("proven")


@pytest.mark.parametrize("number", ["113", "122"])
def test_ac21_a_verify_line_for_the_commit_before_the_last_proves_nothing(number):
    assert judge(merged(number, verified=-2)).message == "verify ran on an older commit"


def test_one_of_the_three_rounds_of_113_alone_does_not_cover_it():
    facts = merged("113")
    review = read_review(HISTORY["113"]["review"])
    last = replace(review, earlier=())
    body = put("", Proof(Verify(facts.head, "6/6", "3/3", "ran"), last))
    assert judge(replace(facts, body=body)).message == "not reviewed: 18e8183"
