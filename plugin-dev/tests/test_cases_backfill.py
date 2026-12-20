# ABOUTME: Tests backfill (OLI-232): landed changes in the window become candidates, test-less ones are skipped with a
# ABOUTME: count, and the batch check stops before the next paid attempt would pass the budget, reporting the funnel.
import io
import json
import subprocess

import evalcases
import pytest
from casetools import backfill
from casetools.capture import capture
from casetools.store import load_cases, save_case, store_dir
from conftest import commit, run_git


def shas(changes):
    return [change.fix for change in changes]


def test_ac4_merges_and_squashes_in_the_window_are_candidates_and_test_less_ones_skipped(case_repo):
    kept, skipped = backfill.candidates(case_repo.path)
    assert shas(kept) == [case_repo.breaks_gate, case_repo.passes_at_start, case_repo.merge]
    assert shas(skipped) == [case_repo.readme]
    merge = kept[-1]
    assert (merge.pr, merge.branch, merge.start) == (
        7,
        "oli-9-fix-add",
        run_git(case_repo.path, "rev-parse", f"{merge.fix}^1"),
    )
    assert (kept[0].pr, kept[0].branch, kept[0].tests) == (11, None, ["tests/test_mul.py"])


@pytest.mark.parametrize(
    ("limit", "days", "expected"),
    [
        (1, 90, ["breaks_gate", "passes_at_start", "readme"]),
        (4, 0, ["breaks_gate", "passes_at_start", "readme", "merge"]),
    ],
)
def test_ac4_the_window_is_the_last_n_or_the_last_days_whichever_reaches_further(case_repo, limit, days, expected):
    kept, skipped = backfill.candidates(case_repo.path, limit, days)
    assert sorted(shas(kept + skipped)) == sorted(getattr(case_repo, name) for name in expected)


def test_a_merge_with_no_pr_in_its_message_still_lands_and_the_default_branch_is_origins(case_repo):
    repo = case_repo.path
    run_git(repo, "switch", "-q", "-c", "side")
    commit(repo, {"tests/test_side.py": "x\n"}, "side work")
    run_git(repo, "switch", "-q", "main")
    run_git(repo, "merge", "-q", "--no-ff", "-m", "Merge branch side", "side")
    run_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD~1")
    run_git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    assert backfill.default_ref(repo) == "origin/main"
    assert case_repo.direct not in shas(backfill.candidates(repo)[0])
    (newest, *_), _ = backfill.candidates(repo, ref="main")
    assert (newest.pr, newest.branch, newest.tests) == (None, None, ["tests/test_side.py"])


def test_ac4_the_candidates_command_lists_them_and_records_the_scan(case_repo):
    out = io.StringIO()
    assert evalcases.main(["--repo", str(case_repo.path), "candidates"], out) == evalcases.OK
    listing = json.loads(out.getvalue())
    assert (listing["scanned"], listing["kept"], listing["skipped"]) == (4, 3, 1)
    assert listing["skipped_changes"] == [{"fix": case_repo.readme, "pr": 8, "subject": "Tweak readme (#8)"}]
    assert listing["candidates"][-1]["tests"] == ["tests/support.py", "tests/test_calc.py", "tests/test_fmt.py"]
    assert backfill.funnel(store_dir(case_repo.path))["scanned"] == 4


@pytest.fixture
def backfilled(case_repo):
    """Every kept candidate captured, plus a second discriminating change, so two cases can reach an attempt."""
    sub = (case_repo.path / "calc.py").read_text() + "\n\ndef sub(a, b):\n    return a - b\n"
    test = "import unittest\n\nfrom calc import sub\n\n\nclass Sub(unittest.TestCase):\n    def test_sub(self):\n        self.assertEqual(sub(3, 1), 2)\n"
    run_git(case_repo.path, "rm", "-q", "BROKEN")
    run_git(case_repo.path, "commit", "-q", "-m", "Unbreak (#12)")
    commit(case_repo.path, {"calc.py": sub, "tests/test_sub.py": test}, "Add sub (#13)")
    folder = store_dir(case_repo.path)
    for change in backfill.candidates(case_repo.path)[0]:
        case = capture(case_repo.path, change.fix, "Do the change.", "issue", pr=change.pr, start=change.start)
        assert case is not None
        save_case(folder, case)
    return folder


def test_ac4b_the_batch_stops_before_an_attempt_would_pass_the_budget(case_repo, backfilled, stub_agent):
    funnel = backfill.run_batch(case_repo.path, 4.5, [stub_agent(cost=3.0)], 30)
    states = sorted(case.state for case in load_cases(backfilled))
    assert funnel["stopped_for_budget"] is True and funnel["spent_usd"] == 3.0
    assert "review" in states and "captured" in states and states.count("review") == 1
    assert {key: funnel[key] for key in ("captured", "review", "total_spent_usd")} == {
        "captured": 4,
        "review": 1,
        "total_spent_usd": 3.0,
    }
    assert funnel["awaiting_check"] == states.count("captured")


def test_ac4b_each_attempt_is_capped_at_what_is_left_and_an_overshoot_is_reported(case_repo, backfilled, tmp_path):
    # Two attempts against a $10 target: the first reports $3, so the second may start (3 + 3 <= 10) capped at the $7
    # left; its own estimate overshoots to $9, and the result says the batch went $2 over rather than hiding it.
    agent = tmp_path / "capped.sh"
    agent.write_text(
        "#!/bin/sh\ncat >/dev/null\n"
        f'echo "$@" >> {tmp_path}/argv\n'
        f"n=$(wc -l < {tmp_path}/argv | tr -d ' ')\n"
        'if [ "$n" = 1 ]; then cost=3; else cost=9; fi\n'
        'echo "{\\"type\\": \\"result\\", \\"total_cost_usd\\": $cost}"\n'
    )
    agent.chmod(0o755)
    funnel = backfill.run_batch(case_repo.path, 10.0, [str(agent)], 30, cap_flag="--max-budget-usd")
    caps = [line.split()[-1] for line in (tmp_path / "argv").read_text().splitlines()]
    assert caps == ["10.00", "7.00"]
    assert (funnel["budget"], funnel["attempt_cap"]) == ("estimated target", "--max-budget-usd")
    assert (funnel["reported_usd"], funnel["estimated_usd"], funnel["over_budget_usd"]) == (12.0, 0.0, 2.0)


def test_ac4b_a_budget_below_the_first_estimate_runs_nothing(case_repo, backfilled, stub_agent):
    out = io.StringIO()
    args = ["--repo", str(case_repo.path), "check", "--all", "--budget", "3.99", "--agent-cmd", stub_agent()]
    assert evalcases.main(args, out) == evalcases.OK
    funnel = json.loads(out.getvalue())
    assert (funnel["stopped_for_budget"], funnel["spent_usd"], funnel["awaiting_check"]) == (True, 0.0, 4)
    # A custom agent command may not take Claude Code's flag, so it runs uncapped against the estimated target.
    assert (funnel["budget"], funnel["attempt_cap"]) == ("estimated target", None)


def test_ac4b_an_unbounded_batch_checks_every_case_and_counts_each_state(case_repo, backfilled, stub_agent):
    funnel = backfill.run_batch(case_repo.path, float("inf"), [stub_agent(cost=None)], 30)
    # Attempts that report no cost count at the first-attempt estimate, never as free.
    assert funnel["stopped_for_budget"] is False and funnel["spent_usd"] == 2 * backfill.FIRST_ATTEMPT_ESTIMATE
    assert (funnel["total_spent_usd"], funnel["attempts_cost_unknown"]) == (0.0, 2)
    assert (funnel["budget"], funnel["reported_usd"], funnel["estimated_usd"]) == ("none", 0.0, 8.0)
    assert (funnel["unhealthy"], funnel["review"], funnel["awaiting_check"]) == (2, 2, 0)
    again = backfill.run_batch(case_repo.path, 0.0, [stub_agent(cost=None)], 30)
    assert (again["stopped_for_budget"], again["review"]) == (False, 2)


def test_a_healthy_case_left_by_a_budget_stop_goes_straight_to_its_attempt(case_repo, backfilled, stub_agent):
    case = next(case for case in load_cases(backfilled) if case.fix == case_repo.merge)
    case.state = "healthy"
    backfill.check_case(case_repo.path, case, [stub_agent(cost=0.5)], 30)
    assert [event["kind"] for event in case.history] == ["captured", "attempt", "overspec"]


def test_ac9_rechecking_an_admitted_case_keeps_it_admitted_when_its_controls_hold(case_repo, backfilled, stub_agent):
    case = next(case for case in load_cases(backfilled) if case.fix == case_repo.merge)
    case.state = "admitted"
    backfill.check_case(case_repo.path, case, [stub_agent(cost=0.5)], 30)
    assert case.state == "admitted" and [event["kind"] for event in case.history][-2:] == ["controls", "recheck"]
    assert not any(event["kind"] == "attempt" for event in case.history)


@pytest.mark.parametrize("stderr", [b"fatal: patch does not apply", "fatal: patch does not apply", None])
def test_a_git_failure_makes_the_case_unhealthy_not_the_batch_fail(case_repo, monkeypatch, stderr):
    case = capture(case_repo.path, case_repo.merge, "x", "issue")
    assert case is not None

    def refuse(repo, case):
        raise subprocess.CalledProcessError(1, ["git", "apply"], stderr=stderr)

    monkeypatch.setattr(backfill, "check_health", refuse)
    backfill.check_case(case_repo.path, case, None, 30)
    assert case.state == "unhealthy" and case.history[-1]["detail"]["command"] == "git apply"
    assert case.history[-1]["detail"]["tail"] == ("fatal: patch does not apply" if stderr else "")
