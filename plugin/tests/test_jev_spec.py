# ABOUTME: Tests the spec family's Jev tools (question-value, adr-worthy): input checks,
# ABOUTME: and the policy code applies to Jev's answers, at the edges of each threshold.
import asyncio

import pytest
from conftest import StubJev, noul, score
from jevtools import spec
from jevtools.registry import BadInput


@pytest.mark.parametrize(
    ("gather", "payload", "message"),
    [
        (spec.gather_rulings, {}, "needs `ruling` or a non-empty `rulings` list"),
        (spec.gather_rulings, {"rulings": "not a list"}, "non-empty `rulings` list"),
        (spec.gather_questions, {"questions": ["q"]}, "input needs a non-empty `request`"),
        (spec.gather_questions, {"request": "r", "questions": [{"options": []}]}, "each question needs"),
        (spec.gather_rulings, {"rulings": [{"why": "x"}]}, "each ruling needs a non-empty `what`"),
    ],
)
def test_gather_rejects_bad_input(gather, payload, message):
    with pytest.raises(BadInput, match=message):
        gather(payload)


def valued(*values: float):
    def answer(tool, state, questions):
        return {name: score(values[int(name[1:])]) for name in questions}

    return answer


def test_question_value_asks_the_most_valuable_frontier_questions_up_to_the_round_size():
    edge = spec.ASK_VALUE
    questions = [
        {"question": "cosmetic", "options": ["a", "b"]},
        {"question": "scope", "options": ["in", "out"]},
        {"question": "blocked", "frontier": False},
        {"question": "behavior"},
        {"id": "custom", "question": "at the cut"},
        "fourth valuable",
    ]
    gathered = spec.gather_questions({"request": "r", "questions": questions, "round_size": 2})
    jev = StubJev(valued(0.4, 2.9, 3.0, 2.2, edge, 2.0))
    result = asyncio.run(spec.question_value(jev, gathered))
    decisions = {q["id"]: q["decision"] for q in result["questions"]}
    assert result["round"] == ["Q2", "Q4"]
    assert decisions == {
        "Q1": "assume",
        "Q2": "ask",
        "Q3": "later",
        "Q4": "ask",
        "custom": "next-round",
        "Q6": "next-round",
    }
    assert [q["id"] for q in result["questions"]] == ["Q2", "Q4", "Q6", "custom", "Q1", "Q3"]
    _tool, state, asked = jev.calls[0]
    assert state["questions"][0] == {"question": "cosmetic", "options": ["a", "b"]}
    assert len(asked["q5"].criteria) == len(spec.VALUE_LEVELS) and "`questions[5]`" in asked["q5"].instructions


def test_question_value_round_defaults_to_five():
    gathered = spec.gather_questions({"request": "r", "question": "one"})
    assert gathered["round_size"] == spec.ROUND_SIZE == 5


@pytest.mark.parametrize(
    ("tests", "offer"),
    [
        ((0.9, 0.8, 0.85), True),
        (tuple(spec.ADR_THRESHOLDS.values()), True),
        ((spec.ADR_THRESHOLDS["hard_to_reverse"] - 0.01, 0.9, 0.9), False),
        ((0.9, spec.ADR_THRESHOLDS["surprising"] - 0.01, 0.9), False),
        ((0.9, 0.9, spec.ADR_THRESHOLDS["trade_off"] - 0.01), False),
    ],
    ids=["all three clear", "each at its threshold", "easy to reverse", "unsurprising", "no real trade-off"],
)
def test_adr_worthy_offers_an_adr_only_when_all_three_clear(tests, offer):
    names = list(spec.ADR_TESTS)
    jev = StubJev(lambda tool, state, questions: {name: noul(p) for name, p in zip(names, tests, strict=True)})
    gathered = spec.gather_rulings({"ruling": "Use GitHub issues, not beads"})
    [result] = asyncio.run(spec.adr_worthy(jev, gathered))["rulings"]
    assert result == {
        "what": "Use GitHub issues, not beads",
        **dict(zip(names, tests, strict=True)),
        "offer_adr": offer,
    }
    assert jev.calls[0][1] == {"ruling": {"what": "Use GitHub issues, not beads"}}
