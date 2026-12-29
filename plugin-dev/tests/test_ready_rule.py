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
    Review,
    State,
    Verdict,
    Verify,
    judge,
    parse,
    put,
    read_review,
)

BASE, ONE, TWO, THREE, SIDE = (letter * 40 for letter in "abcde")
MAIN = "f" * 40
LINE = [Commit(ONE, (BASE,)), Commit(TWO, (ONE,)), Commit(THREE, (TWO,))]
AXES = {"Standards": "completed", "Spec": "completed"}
VERIFIED = Verify(THREE, "6/6", "21/21", "ran")
REVIEWED = Review(BASE, THREE, 1, "workflow", AXES, "ran", comment="https://linear.app/x/issue/OLI-1#comment-2")
PROVEN = Proof(VERIFIED, REVIEWED)


def facts(proof: Proof | None = PROVEN, *, draft=False, commits=LINE, head=THREE, **more) -> Facts:
    return Facts(head, draft, put("What it does.\n", proof) if proof else "What it does.\n", commits, **more)


def review(**changed) -> Proof:
    return replace(PROVEN, review=replace(REVIEWED, **changed))


def finding(severity: str, outcome: str, name="1") -> Finding:
    return Finding(name, severity, outcome)


def test_ac1_a_proof_that_covers_the_latest_commit_is_proven():
    assert judge(facts()) == Verdict(State.PROVEN, "proven: verify and review cover ddddddd")


DAMAGED = put("", PROVEN).replace('"round": 1', '"round": 1,,')
UNPROVEN = {
    "no-block": (facts(None), "no proof from verify or review"),
    "empty-block": (facts(Proof()), "no proof from verify or review"),
    "older-verify": (facts(replace(PROVEN, verify=replace(VERIFIED, commit=TWO))), "verify ran on an older commit"),
    "no-verify": (facts(replace(PROVEN, verify=None)), "no verify on record"),
    "no-review": (facts(replace(PROVEN, review=None)), "no review on record"),
    "failed-axis": (
        facts(review(axes=AXES | {"Spec": "failed: the reviewer did not return"})),
        "review is incomplete on Spec",
    ),
    "both-axes-failed": (
        facts(review(axes={"Standards": "failed: x", "Spec": "failed: y"})),
        "review is incomplete on Standards and Spec",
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
        facts(Proof(replace(VERIFIED, commit=ONE), None)),
        "verify ran on an older commit; no review on record",
    ),
    "damaged-block": (Facts(THREE, False, DAMAGED, LINE), "the proof block can't be read"),
    "cut-block": (Facts(THREE, False, "<!-- compost-proof 1 {", LINE), "the proof block can't be read"),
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
        replace(REVIEWED, findings=(finding("major", "fixed"),), after=(After(SIDE, Kind.FIX, "1"),)),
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
    long = facts(
        Proof(
            replace(VERIFIED, commit=ONE),
            replace(
                REVIEWED,
                head=ONE,
                axes=axes,
                findings=tuple(finding("major", "open", str(n)) for n in range(1200)),
            ),
        )
    )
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
    "findings": [{"id": "S1", "severity": "major", "outcome": "fixed", "commits": [THREE]}],
}


def test_a_review_record_reads_back_whole():
    assert read_review(RECORD) == Review(
        BASE, TWO, 2, "by hand", AXES, "ran", (Finding("S1", "major", "fixed", (THREE,)),)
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
        ({"axes": AXES | {"Spec": "failed"}}, "Spec must be completed, or"),
        ({"axes": AXES | {"Spec": 1}}, "Spec must be completed, or"),
        ({"built_in": " "}, "built_in must be text"),
        ({"comment": 5}, "comment must be a link"),
        ({"findings": "none"}, "findings must be a list"),
        ({"findings": [{"id": "S 1", "severity": "major", "outcome": "fixed"}]}, "a finding's id"),
        ({"findings": [{"id": "1", "severity": "huge", "outcome": "fixed"}]}, "finding 1: severity"),
        ({"findings": [{"id": "1", "severity": "major", "outcome": "ignored"}]}, "finding 1: outcome"),
        ({"findings": [{"id": "1", "severity": "major", "outcome": "fixed", "commits": "x"}]}, "finding 1: commits"),
        ({"findings": [{"id": "1", "severity": "minor", "outcome": "open"}] * 2}, "two findings share an id"),
        ({"earlier": [[BASE, ONE]]}, "earlier must be a list of objects"),
        ({"earlier": [{"base": BASE}]}, "head must be a full commit SHA"),
        ({"after": [{"commit": THREE, "kind": "tidy"}]}, "a later commit's kind"),
        ({"after": [{"commit": THREE, "kind": "fix", "finding": "S9"}]}, "a fix must name a finding"),
    ],
)
def test_a_record_that_lacks_what_it_must_hold_is_refused(changed, problem):
    with pytest.raises(ProofError, match=problem):
        read_review(RECORD | changed)


def test_the_block_says_the_same_in_words():
    said = put(
        "",
        Proof(
            VERIFIED,
            replace(
                REVIEWED,
                axes=AXES | {"Spec": "skipped: no spec found"},
                findings=(finding("major", "fixed"), finding("minor", "refuted", "2")),
                after=(After(ONE, Kind.MERGE), After(TWO, Kind.VERSION), After(THREE, Kind.FIX, "1")),
            ),
        ),
    )
    assert "- Verify passed on ddddddd: gates 6/6, criteria 21/21, proof level ran." in said
    assert (
        "- Review round 1 (workflow) covered ddddddd. Findings: 1 fixed, 1 refuted. Spec skipped: no spec found. "
        "[Its comment](https://linear.app/x/issue/OLI-1#comment-2).\n"
        "  - After it, bbbbbbb: a merge of the target branch.\n"
        "  - After it, ccccccc: only the version and the changelog.\n"
        "  - After it, ddddddd: a fix for finding 1.\n"
    ) in said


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
            "Goal\n<!-- compost-proof 1 {cut\nCloses #1\n", "Goal\n{}Closes #1\n", id="a-cut-block-loses-one-line"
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
    proof = Proof(VERIFIED, replace(REVIEWED, axes=AXES | {"Spec": f"skipped: {json.dumps(words)}"}))
    written = put(body, proof)
    assert parse(written) == proof
    assert written.startswith(body)
