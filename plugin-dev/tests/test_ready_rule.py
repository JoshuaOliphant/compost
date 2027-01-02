# ABOUTME: Tests ready_rule.py: the verdict on a pull request for each state of its proof and commits, and the proof block
# ABOUTME: itself, which survives being written, read and written again without touching the text around it.
import json
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st
from ready_rule import (
    After,
    Commit,
    Facts,
    Finding,
    Kind,
    Proof,
    ProofError,
    Round,
    State,
    Verdict,
    Verify,
    gathered,
    judge,
    parse,
    put,
    read_round,
)

BASE, ONE, TWO, THREE, SIDE = (letter * 40 for letter in "abcde")
MAIN = "f" * 40
LINE = [Commit(ONE, (BASE,)), Commit(TWO, (ONE,)), Commit(THREE, (TWO,))]
AXES = {"Standards": "completed", "Spec": "completed"}
VERIFIED = Verify(THREE, "6/6", "21/21", "ran")
NOW = "2026-12-29T10:00:00+00:00"
LINK = "https://linear.app/x/issue/OLI-1#comment-2"
REVIEWED = Round(BASE, THREE, 1, "workflow", AXES, "ran", LINK, NOW, NOW)
PROVEN = Proof(VERIFIED, (REVIEWED,))


def facts(proof: Proof | None = PROVEN, *, draft=False, commits=LINE, head=THREE, **more) -> Facts:
    return Facts(head, draft, put("What it does.\n", proof) if proof else "What it does.\n", commits, **more)


def review(after=(), **changed) -> Proof:
    return Proof(VERIFIED, (replace(REVIEWED, **changed),), after)


def finding(severity: str, outcome: str, name="1") -> Finding:
    return Finding(name, severity, outcome, (THREE,) if outcome == "fixed" else ())


def later(hour: int, **changed) -> Round:
    at = f"2026-12-29T{hour}:00:00+00:00"
    return replace(REVIEWED, **{"time": at, "first": at, **changed})


def test_ac1_a_proof_that_covers_the_latest_commit_is_proven():
    assert judge(facts()) == Verdict(State.PROVEN, "proven: verify and review cover ddddddd")


FAILED_SPEC = AXES | {"Spec": "failed: the reviewer did not return"}
DAMAGED = put("", PROVEN).replace('"round": 1', '"round": 1,,')
UNPROVEN = {
    "no-block": (facts(None), "no proof from verify or review"),
    "empty-block": (facts(Proof()), "no proof from verify or review"),
    "older-verify": (facts(replace(PROVEN, verify=replace(VERIFIED, commit=TWO))), "verify ran on an older commit"),
    "no-verify": (facts(replace(PROVEN, verify=None)), "no verify on record"),
    "no-review": (facts(Proof(VERIFIED)), "no review on record"),
    "failed-axis": (
        facts(review(axes=FAILED_SPEC)),
        "review is incomplete on Spec",
    ),
    "both-axes-failed": (
        facts(review(axes={"Standards": "failed: x", "Spec": "failed: y"})),
        "review is incomplete on Standards and Spec",
    ),
    "last-round-failed-though-an-earlier-one-read-it-all": (
        facts(Proof(VERIFIED, (REVIEWED, later(11, round=2, axes=FAILED_SPEC)))),
        "review is incomplete on Spec",
    ),
    "failed-round-of-commits-no-other-read": (
        facts(Proof(VERIFIED, (replace(REVIEWED, head=TWO, axes=FAILED_SPEC), later(11, base=TWO)))),
        "review is incomplete on Spec",
    ),
    "open-in-an-earlier-round-under-an-id-used-again": (
        facts(
            Proof(
                VERIFIED,
                (
                    replace(REVIEWED, findings=(finding("blocker", "open"),)),
                    later(11, round=2, findings=(finding("minor", "refuted"),)),
                ),
            )
        ),
        "review has 1 open finding",
    ),
    "open-blocker": (facts(review(findings=(finding("blocker", "open"),))), "review has 1 open finding"),
    "parked-major-counts-as-open": (
        facts(review(findings=(finding("major", "parked"), finding("major", "open", "2")))),
        "review has 2 open findings",
    ),
    "commits-after-the-review": (facts(review(head=ONE)), "not reviewed: ccccccc and 1 more"),
    "review-of-another-branch": (facts(review(head=SIDE)), "not reviewed: bbbbbbb and 2 more"),
    "review-that-began-partway": (facts(review(base=ONE)), "not reviewed: bbbbbbb"),
    "commits-that-could-not-be-listed": (facts(whole=False), "too many commits to check"),
    "two-gaps": (
        facts(Proof(replace(VERIFIED, commit=ONE))),
        "verify ran on an older commit; no review on record",
    ),
    "damaged-block": (Facts(THREE, False, DAMAGED, LINE), "the proof block can't be read"),
    "cut-block": (Facts(THREE, False, "<!-- compost-proof 1 {", LINE), "the proof block can't be read"),
    "deeply-nested-block": (
        Facts(THREE, False, f"<!-- compost-proof 1 {{{'[' * 100_000}}} -->", LINE),
        "the proof block can't be read",
    ),
    "two-blocks": (Facts(THREE, False, put("", PROVEN) * 2, LINE), "the proof block can't be read"),
    "newer-block": (
        Facts(THREE, False, "<!-- compost-proof 2 {} -->\n", LINE),
        "the proof block is newer than this check, which needs an update",
    ),
}


@pytest.mark.parametrize(("pull", "missing"), UNPROVEN.values(), ids=UNPROVEN)
def test_ac2_an_unproven_pull_request_says_what_is_missing(pull, missing):
    assert judge(pull) == Verdict(State.MISSING, missing)


@pytest.mark.parametrize(("pull", "missing"), UNPROVEN.values(), ids=UNPROVEN)
def test_ac4_a_draft_waits_with_the_same_message(pull, missing):
    assert judge(replace(pull, draft=True)) == Verdict(State.WAITING, missing)


def test_a_proven_draft_passes_too():
    assert judge(facts(draft=True)).state is State.PROVEN


def test_ac3_a_new_commit_takes_the_proof_away_until_the_block_accounts_for_it():
    pushed = facts(commits=[*LINE, Commit(SIDE, (THREE,))], head=SIDE)
    assert judge(pushed) == Verdict(State.MISSING, "verify ran on an older commit; not reviewed: eeeeeee")

    accounted = Proof(
        replace(VERIFIED, commit=SIDE),
        (replace(REVIEWED, findings=(Finding("1", "major", "fixed", (SIDE,)),)),),
        (After(SIDE, Kind.FIX, "1"),),
    )
    assert judge(replace(pushed, body=put(pushed.body, accounted))) == Verdict(
        State.PROVEN, "proven: verify and review cover eeeeeee; 1 fixed after review"
    )


@pytest.mark.parametrize(
    ("parents", "state"),
    [
        pytest.param((TWO, MAIN), State.PROVEN, id="a-real-merge"),
        pytest.param((TWO,), State.MISSING, id="one-parent-is-no-merge"),
    ],
)
def test_a_commit_listed_as_a_merge_must_be_one(parents, state):
    commits = [*LINE[:2], Commit(THREE, parents)]
    assert judge(facts(review(head=TWO, after=(After(THREE, Kind.MERGE),)), commits=commits)).state is state


def test_ac9_a_spec_axis_with_no_spec_counts_and_the_status_says_so():
    skipped = review(axes=AXES | {"Spec": "skipped: no spec found"})
    assert judge(facts(skipped)) == Verdict(
        State.PROVEN, "proven: verify and review cover ddddddd; no spec to compare with"
    )


def test_rounds_of_each_part_add_up_and_a_round_run_again_makes_good_a_failed_one():
    parts = (
        replace(REVIEWED, head=TWO, axes=FAILED_SPEC),
        later(11, base=TWO),
        later(12, head=TWO, round=2),
    )
    assert judge(facts(Proof(VERIFIED, parts))).state is State.PROVEN
    assert judge(facts(Proof(VERIFIED, parts[1:2]))).message == "not reviewed: bbbbbbb and 1 more"


def test_a_round_of_one_lane_reads_nothing_of_the_lane_its_base_holds():
    """As compost:implement gives them for a lane landed by a merge: the base is the branch, with the other lane in it."""
    lanes = [Commit(ONE, (BASE,)), Commit(TWO, (BASE,)), Commit(THREE, (ONE, TWO))]
    second = review((After(THREE, Kind.MERGE),), base=ONE, head=TWO)
    assert judge(facts(second, commits=lanes)).message == "not reviewed: bbbbbbb"


@pytest.mark.parametrize(
    ("failed", "state"), [pytest.param(2, State.MISSING, id="the-last"), pytest.param(1, State.PROVEN, id="the-first")]
)
def test_recording_a_round_again_does_not_make_it_the_last_one(failed, state):
    rounds = [later(10 + n, round=n, axes=FAILED_SPEC if n == failed else AXES) for n in (1, 2)]
    again = replace(rounds[0], time="2026-12-29T13:00:00+00:00", first="2026-12-29T13:00:00+00:00")
    assert judge(facts(Proof(VERIFIED, gathered([*rounds, again])))).state is state


def test_a_round_recorded_again_updates_what_it_names_whatever_order_the_records_come_in():
    first = replace(REVIEWED, findings=(finding("major", "open"), finding("major", "open", "2")))
    again = later(11, findings=(finding("major", "fixed"),))
    other = later(12, round=2, findings=(finding("major", "parked"),))
    for records in ([first, again, other], [other, again, first], [again, first, other, first]):
        held = gathered(records)
        assert [(one.round, one.first, one.time) for one in held] == [
            (1, REVIEWED.time, again.time),
            (2, other.time, other.time),
        ]
        assert {one.id: one.outcome for one in held[0].findings} == {"1": "fixed", "2": "open"}
        assert held[1] == other
        assert gathered([*held, *records]) == held


def test_a_spec_read_by_a_later_round_leaves_no_word_that_there_was_none():
    without = replace(REVIEWED, axes=AXES | {"Spec": "skipped: no spec found"})
    assert (
        judge(facts(Proof(VERIFIED, (without, later(11, round=2))))).message
        == "proven: verify and review cover ddddddd"
    )
    assert judge(facts(Proof(VERIFIED, (without, later(11, base=TWO))))).message.endswith("no spec to compare with")


@pytest.mark.parametrize(
    "harmless", [finding("minor", "open"), finding("blocker", "refuted"), finding("blocker", "fixed")]
)
def test_a_minor_a_refuted_or_a_fixed_finding_keeps_nothing_back(harmless):
    assert judge(facts(review(findings=(harmless,)))).state is State.PROVEN


@pytest.mark.parametrize(
    ("axes", "ending"),
    [
        (AXES, "review has 1200 open findings; not reviewed: ccccccc and 248 more"),
        (
            {"Standards": "failed: x", "Spec": "failed: y"},
            "review is incomplete on Standards and Spec; review has 1200 open findings",
        ),
    ],
)
def test_the_longest_message_fits_in_a_status_description(axes, ending):
    found = tuple(finding("major", "open", str(n)) for n in range(1200))
    long = facts(Proof(replace(VERIFIED, commit=ONE), (replace(REVIEWED, head=ONE, axes=axes, findings=found),)))
    message = judge(replace(long, commits=[*LINE, *(Commit(f"{n:040x}", (THREE,)) for n in range(247))])).message
    assert message.endswith(ending)
    assert len(message) <= 140


RECORD = {
    "base": BASE,
    "head": TWO,
    "round": 2,
    "path": "by hand",
    "axes": AXES,
    "built_in": "ran",
    "comment": LINK,
    "time": "2026-12-29T10:00:00.5+00:00",
    "findings": [{"id": "S1", "severity": "major", "outcome": "fixed", "commits": [THREE]}],
}


def test_a_round_reads_back_whole():
    found = (Finding("S1", "major", "fixed", (THREE,)),)
    assert read_round(RECORD) == Round(
        BASE, TWO, 2, "by hand", AXES, "ran", LINK, RECORD["time"], RECORD["time"], found
    )


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        ({"base": "abc123"}, "base must be a full commit SHA"),
        ({"head": None}, "head must be a full commit SHA"),
        ({"round": 0}, "round must be"),
        ({"round": "2"}, "round must be"),
        ({"path": "skimmed"}, "path must be one of"),
        ({"axes": "both"}, "axes must be an object"),
        ({"round": True}, "round must be"),
        ({"axes": {"Standards": "completed"}}, "axes must name Standards and Spec"),
        ({"axes": AXES | {"Spec": "failed"}}, "Spec must be .completed."),
        ({"axes": AXES | {"Spec": "failed: "}}, "Spec must be .completed."),
        ({"axes": AXES | {"Spec": 1}}, "Spec must be .completed."),
        ({"axes": AXES | {"Spec": "skipped: ran out of time"}}, "Spec must be .completed."),
        ({"axes": AXES | {"Standards": "skipped: no spec found"}}, "Standards must be .completed."),
        ({"axes": AXES | {"Tests": "completed"}}, "axes must name Standards and Spec"),
        ({"built_in": " "}, "built_in must be text"),
        ({"built_in": 5}, "built_in must be text"),
        ({"comment": ""}, "comment must be text"),
        ({"time": "yesterday"}, "time must be"),
        ({"time": "2026-12-29T10:00:00"}, "time must be"),
        ({"first": ""}, "first must be"),
        ({"findings": "none"}, "findings must be a list"),
        ({"findings": {}}, "findings must be a list"),
        ({"findings": ["none"]}, "findings must be a list"),
        ({"findings": [{"id": 1, "severity": "major", "outcome": "open"}]}, "a finding's id"),
        ({"findings": [{"id": "S 1", "severity": "major", "outcome": "fixed"}]}, "a finding's id"),
        ({"findings": [{"id": "1", "severity": "huge", "outcome": "fixed"}]}, "finding 1: severity"),
        ({"findings": [{"id": "1", "severity": "major", "outcome": "ignored"}]}, "finding 1: outcome"),
        ({"findings": [{"id": "1", "severity": "major", "outcome": "fixed", "commits": "x"}]}, "finding 1: commits"),
        ({"findings": [{"id": "1", "severity": "major", "outcome": "fixed"}]}, "finding 1: a fixed one must name"),
        ({"findings": [{"id": "1", "severity": "minor", "outcome": "open"}] * 2}, "two findings share an id"),
    ],
)
def test_a_record_that_lacks_what_it_must_hold_is_refused(changed, problem):
    with pytest.raises(ProofError, match=problem):
        read_round(RECORD | changed)


@pytest.mark.parametrize(
    "after",
    [
        pytest.param({"commit": THREE, "kind": "tidy"}, id="unknown-kind"),
        pytest.param({"commit": THREE, "kind": "fix", "finding": "S9"}, id="no-such-finding"),
        pytest.param({"commit": SIDE, "kind": "fix", "finding": "S1"}, id="a-commit-the-finding-does-not-name"),
        pytest.param({"commit": THREE, "kind": "fix", "finding": "S2"}, id="a-finding-that-was-not-fixed"),
    ],
)
def test_a_block_that_accounts_for_a_commit_without_a_reason_cannot_be_read(after):
    refuted = {"id": "S2", "severity": "major", "outcome": "refuted", "commits": [THREE]}
    record = RECORD | {"findings": [*RECORD["findings"], refuted]}
    line = json.dumps({"verify": None, "rounds": [record], "after": [after]})
    with pytest.raises(ProofError):
        parse(f"<!-- compost-proof 1 {line} -->\n")


def test_the_block_says_the_same_in_words():
    said = put(
        "",
        review(
            (After(ONE, Kind.MERGE), After(TWO, Kind.VERSION), After(THREE, Kind.FIX, "1")),
            axes=AXES | {"Spec": "skipped: no spec found"},
            findings=(finding("major", "fixed"), finding("minor", "refuted", "2")),
        ),
    )
    assert (
        "**Proof**\n\n"
        "- Verify passed on ddddddd: gates 6/6, criteria 21/21, proof level ran.\n"
        "- Review round 1 (workflow) read up to ddddddd. Findings: 1 fixed, 1 refuted. Spec skipped: no spec found. "
        "[Its comment](https://linear.app/x/issue/OLI-1#comment-2).\n"
        "- After the review, bbbbbbb: a merge of the target branch.\n"
        "- After the review, ccccccc: only the version and the changelog.\n"
        "- After the review, ddddddd: a fix for finding 1.\n"
        "<!-- /compost-proof -->\n"
    ) in said


def test_a_round_recorded_before_the_pull_request_was_open_says_its_comment_is_there():
    said = put("", review(comment="in session"))
    assert "Findings: none. Its comment is on this pull request.\n" in said


def test_a_round_that_found_nothing_says_so():
    assert "read up to ddddddd. Findings: none. [Its comment]" in put("", PROVEN)


FENCED = "```\n<!-- compost-proof 1 { } -->\n```\n"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param("", "{}", id="empty"),
        pytest.param("Goal\n", "Goal\n\n{}", id="added-at-the-end"),
        pytest.param("Goal", "Goal\n\n{}", id="no-last-newline"),
        pytest.param(f"Goal\r\n\r\n{FENCED}", f"Goal\r\n\r\n{FENCED}\n{{}}", id="an-example-in-a-fence-is-no-block"),
        pytest.param(f"Goal\n\n{put('', Proof(VERIFIED))}\nCloses #1\n", "Goal\n\n{}\nCloses #1\n", id="replaced"),
        pytest.param(
            f"{put('Goal', Proof(VERIFIED))}\nCloses #1\n{put('', PROVEN)}",
            "Goal\n\n{}\nCloses #1\n",
            id="two-blocks-become-one",
        ),
        pytest.param(
            "Goal\n\n\n<!-- compost-proof 1 {cut\nCloses #1\n**Proof**\n",
            "Goal\n\n\n{}Closes #1\n**Proof**\n",
            id="a-cut-block-loses-one-line",
        ),
        pytest.param(
            f"Goal\n{put('', PROVEN).replace('<!-- /compost-proof -->', '')}Closes #1\n",
            "Goal\n{}\nCloses #1\n",
            id="a-block-that-lost-its-last-line-leaves-no-words-behind",
        ),
        pytest.param(
            "Goal\n" + put("", PROVEN).replace("<!-- /", "Please check X.\n<!-- /") + "Closes #1\n",
            "Goal\n{}Please check X.\nCloses #1\n",
            id="a-line-typed-into-the-block-moves-below-it",
        ),
    ],
)
def test_ac6_writing_the_proof_leaves_the_rest_of_the_text_alone(before, after):
    written = put(before, PROVEN)
    assert written == after.replace("{}", put("", PROVEN), 1)
    assert put(written, PROVEN) == written


def test_a_proof_is_not_hidden_in_a_fence_nobody_closed():
    with pytest.raises(ProofError, match="never closed"):
        put("Goal\n```\nsample", PROVEN)


@given(st.text(alphabet=st.characters(blacklist_categories=["Cs"], blacklist_characters="`~")), st.text(min_size=1))
def test_any_text_keeps_its_words_and_gives_the_proof_back(body, words):
    proof = Proof(VERIFIED, (replace(REVIEWED, axes=AXES | {"Spec": f"failed: {words}"}),))
    written = put(body, proof)
    assert parse(written) == proof
    assert put(written, proof) == written
    assert written.startswith(body)
