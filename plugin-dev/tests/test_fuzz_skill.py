# ABOUTME: compost:fuzz keeps the rules its spec's acceptance criteria name (OLI-688), and the sample app that a fresh
# ABOUTME: agent fuzzed from the skill alone (plugin-dev/fuzz-sample) still passes its own suite, fuzzer included.
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import PLUGIN_ROOT

SKILL = PLUGIN_ROOT / "skills" / "fuzz"
SAMPLE = PLUGIN_ROOT.parent / "plugin-dev" / "fuzz-sample"
SLOW_SAMPLE_TESTS = (
    "test_the_same_histories_hold_every_time",
    "test_a_planted_bug_is_seen_and_a_harmless_change_is_not",
)
"""The sample's fuzzing tests, which take nearly all its suite's time."""


def flat(text: str) -> str:
    return " ".join(text.replace("\n   > ", "\n   ").split())


def part(name: str) -> str:
    """`start`, a numbered step by its bold title, or `section`: the Fuzzing section's template."""
    if name == "section":
        reference = (SKILL / "references" / "what-blinds-a-fuzzer.md").read_text()
        return flat(re.search(r"^````markdown\n(.*?)^````$", reference, re.MULTILINE | re.DOTALL).group(1))
    text = (SKILL / "SKILL.md").read_text()
    if name == "start":
        return flat(text.split("## Where to start", 1)[1].split("## Steps", 1)[0])
    return re.split(r" \d+\. \*\*| ## ", flat(text).split(f"**{name}**", 1)[1], maxsplit=1)[0]


@pytest.mark.parametrize(
    ("where", "phrases"),
    [
        pytest.param(
            "Plan it.",
            ["Pick one target", "share stored state", "closed bug issues", "Name up to two you passed over, and why"],
            id="AC-1",
        ),
        pytest.param(
            "Plan it.", ["stores nothing gets no fuzzer: say so", "`compost:implement`'s property tests"], id="AC-2"
        ),
        pytest.param(
            "Plan it.", ["**Stand-ins** for anything real", "can't be separated from the real thing"], id="AC-3"
        ),
        pytest.param(
            "Plan it.",
            ["each with its source", "or mark it (assumed)", "The user approves this plan before anything is built"],
            id="AC-4",
        ),
        pytest.param(
            "Plan it.",
            [
                "say why any doesn't apply",
                "nothing the person made is lost without a word",
                "did what it says and nothing else",
                "a step that refused changed nothing",
                "a step with no reason to refuse works",
                "no change that should be shown is hidden",
                "the person can always see where they are and go on",
                "can be run again",
                "two at once both count",
            ],
            id="AC-5",
        ),
        pytest.param(
            "Build it",
            [
                "A step that never ends is a failure too.",
                "A case is plain data",
                "play one case and show each step's output",
                "0 for nothing new, 1 for news, 2 when it didn't start, failed, or hardly did anything",
                "2 wins over 1",
                "so an ordinary input failing the same check is still new",
                "writes only in its own temporary folder",
                "the same histories every time, in under a minute",
                "An open case has to break, and a fixed one has to pass.",
                "Leave out a possible security weakness",
                "with the proof as unfinished",
            ],
            id="AC-3-6-11-15-16-20",
        ),
        pytest.param(
            "Prove it.",
            [
                "at least one bug for each promise",
                "one for each command",
                "every bug the repo has already fixed",
                "the app without it doesn't",
            ],
            id="AC-7",
        ),
        pytest.param(
            "Prove it.",
            ["fresh subagent", "without the list or the git history", "a round misses none, or after three rounds"],
            id="AC-8",
        ),
        pytest.param(
            "start",
            ["an unfinished proof: step 3, even when asked for the schedule", "a finished proof: step 4 when asked"],
            id="AC-9",
        ),
        pytest.param("The pass.", ["means the fuzzer needs work, not a quiet week"], id="AC-10"),
        pytest.param("The pass.", ["again from a new clone, then do the same steps by hand"], id="AC-12"),
        pytest.param("The pass.", ["one issue a cause", "at most three a pass", "Name the others"], id="AC-13-14"),
        pytest.param(
            "The pass.",
            ["no commit, pull request or public log", "private to the user", "only after the fix is released"],
            id="AC-17",
        ),
        pytest.param(
            "Hand over the schedule.",
            [
                "**Creating the schedule is theirs.**",
                "no push access and no compost",
                "nothing only when both commands exit 0",
            ],
            id="AC-18-19",
        ),
        pytest.param(
            "section",
            [
                "exit 0 nothing new, 1 something to file",
                "2 the fuzzer failed or did too little",
                "**Proof:** <unfinished: what is missing | at <commit>",
                "It needs no push access.",
                "**Both exit 0:** say nothing.",
                "File it only when the app is wrong",
                "At most three new issues a run",
                "Never in a commit, a pull request or a public log.",
                "Its case joins the repo only after the fix is released.",
                "open or were turned down, not the fixed ones",
            ],
            id="AC-10-to-19-in-the-repo",
        ),
    ],
)
def test_fuzz_keeps_the_rules_its_acceptance_criteria_name(where, phrases):
    text = part(where)
    for phrase in phrases:
        assert phrase in text, f"fuzz's {where!r} lost {phrase!r}"


def test_the_skill_stays_short():
    assert len((SKILL / "SKILL.md").read_text().split()) <= 1200


@pytest.mark.skipif(sys.platform != "linux", reason="the sample's fuzzer cuts its app with Linux's process limits")
def test_the_samples_own_suite_passes_with_its_fuzzer(tmp_path: Path):
    """In processes of their own: the fuzzer stops any write outside its folder, coverage's data file included.

    Its two fuzzing tests take nearly all the time, so each runs in its own process beside the rest of the suite."""
    alone = [f"tests/test_fuzz.py::{name}" for name in SLOW_SAMPLE_TESTS]
    shares = [[node] for node in alone] + [["tests", *(f"--deselect={node}" for node in alone)]]
    runs = [
        subprocess.Popen(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:pytest_cov", *share],
            cwd=SAMPLE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for share in shares
    ]
    said = [(share, *run.communicate(), run.returncode) for share, run in zip(shares, runs, strict=True)]
    failed = [f"{share}\n{out[-3000:]}{err[-1000:]}" for share, out, err, code in said if code != 0]
    assert not failed, "\n\n".join(failed)
