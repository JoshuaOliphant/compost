# ABOUTME: Tests the request-only check (OLI-231): one attempt that sees only the request, each held-back test file
# ABOUTME: scored alone against it, failures flagged for review, and the user's keep/drop ruling rechecking health.
import io

import evalcases
import pytest
from casetools import overspec, rules
from casetools.capture import capture
from casetools.sandbox import clone_at, fix_patch
from casetools.store import load_case, save_case, store_dir
from conftest import FIXED_CALC, run_git


def healthy(case_repo, source="issue"):
    case = capture(case_repo.path, case_repo.merge, "Fix add; format with fmt.", source)
    assert case is not None
    case.state = "healthy"
    return case


def attempt(case_repo, case, calc: str) -> bytes:
    """A patch from the case's start that writes `calc.py` as given: what a request-only agent might do."""
    with clone_at(case_repo.path, case.start) as clone:
        (clone / "calc.py").write_text(calc)
        return run_git(clone, "diff").encode() + b"\n"


ONE_PLACE = FIXED_CALC.replace(":.2f", ":.1f")


def test_ac7_a_test_the_request_never_asked_for_is_flagged_with_its_output(case_repo, stub_agent):
    case = healthy(case_repo)
    agent = [stub_agent(attempt(case_repo, case, ONE_PLACE), cost=1.25)]
    overspec.flag_overspec(case_repo.path, case, agent, 30)
    assert case.state == "review"
    assert [entry["test"] for entry in case.flagged] == ["tests/test_fmt.py"]
    assert "5.0" in case.flagged[0]["output"] and case.flagged[0]["check"].startswith("Suite")
    attempt_event = next(event for event in case.history if event["kind"] == "attempt")
    assert attempt_event["detail"]["cost_usd"] == 1.25 and attempt_event["detail"]["solved"] is False


def test_ac7_attribution_judges_by_the_rules_the_trial_read(case_repo, stub_agent, monkeypatch):
    case = healthy(case_repo)
    reads = []
    read = rules.Rules.read.__func__
    monkeypatch.setattr(rules.Rules, "read", classmethod(lambda cls, *args: reads.append(args) or read(cls, *args)))
    overspec.flag_overspec(case_repo.path, case, [stub_agent(attempt(case_repo, case, ONE_PLACE))], 30)
    assert [entry["test"] for entry in case.flagged] == ["tests/test_fmt.py"] and len(reads) == 1


@pytest.mark.parametrize(("source", "state"), [("issue", "admitted"), ("pr-description", "review")])
def test_ac7_an_attempt_that_passes_everything_admits_unless_the_request_was_a_pr_description(
    case_repo, stub_agent, source, state
):
    case = healthy(case_repo, source)
    overspec.flag_overspec(case_repo.path, case, [stub_agent(fix_patch(case_repo.path, case))], 30)
    assert (case.state, case.flagged) == (state, [])


def test_ac7_a_timed_out_attempt_flags_every_test_file(case_repo, stub_agent):
    case = healthy(case_repo)
    overspec.flag_overspec(case_repo.path, case, [stub_agent(extra="sleep 20")], 0.3)
    assert case.state == "review"
    assert [entry["test"] for entry in case.flagged] == ["tests/test_calc.py", "tests/test_fmt.py"]
    # An empty attempt fails both files too; the output is what says the timeout flagged them.
    assert {entry["output"] for entry in case.flagged} == {"the attempt timed out"}


def test_ac7_an_attempt_that_read_the_answer_goes_to_review(case_repo, stub_agent):
    case = healthy(case_repo)
    agent = [stub_agent(fix_patch(case_repo.path, case), extra=f"echo {case.fix}")]
    assert overspec.flag_overspec(case_repo.path, case, agent, 30).state == "review"


@pytest.mark.parametrize(
    ("extra", "why"),
    [
        ("touch BROKEN", "the attempt fails with no held-back test in place: Lint"),
        ("touch .git/index.lock", "unscorable"),
    ],
)
def test_ac7_an_attempt_that_fails_on_its_own_goes_to_review_with_no_test_blamed(case_repo, stub_agent, extra, why):
    case = healthy(case_repo)
    overspec.flag_overspec(case_repo.path, case, [stub_agent(extra=extra)], 30)
    assert (case.state, case.flagged) == ("review", [])
    noted = [event["detail"] for event in case.history if event["kind"] in ("attempt", "overspec")]
    assert any(why in str(detail) for detail in noted)


def in_review(case_repo, stub_agent):
    case = healthy(case_repo)
    overspec.flag_overspec(case_repo.path, case, [stub_agent(attempt(case_repo, case, ONE_PLACE))], 30)
    save_case(store_dir(case_repo.path), case)
    return case


def review(case_repo, case_id, *args):
    out = io.StringIO()
    return evalcases.main(["--repo", str(case_repo.path), "review", case_id, *args], out), out.getvalue()


def test_ac8_dropping_a_flagged_test_rechecks_health_and_admits(case_repo, stub_agent):
    case = in_review(case_repo, stub_agent)
    code, said = review(case_repo, case.id, "--drop", "tests/test_fmt.py")
    assert (code, said.strip()) == (evalcases.OK, f"{case.id}: admitted")
    ruled = load_case(store_dir(case_repo.path), case.id)
    assert ruled.tests == ["tests/support.py", "tests/test_calc.py"] and ruled.flagged == []
    assert ruled.rulings[0]["drop"] == ["tests/test_fmt.py"] and ruled.rulings[0]["at"].endswith("Z")
    assert ruled.history[-1]["kind"] == "ruling"


def test_ac8_keeping_every_flagged_test_admits_a_still_healthy_case(case_repo, stub_agent):
    case = in_review(case_repo, stub_agent)
    assert review(case_repo, case.id, "--keep", "tests/test_fmt.py")[1].strip() == f"{case.id}: admitted"


def test_ac8_a_drop_that_leaves_the_case_unhealthy_keeps_it_out(case_repo, stub_agent):
    case = in_review(case_repo, stub_agent)
    code, said = review(case_repo, case.id, "--drop", "tests/test_fmt.py", "tests/test_calc.py", "tests/support.py")
    assert said.startswith(f"{case.id}: unhealthy (no held-back tests left)")


@pytest.mark.parametrize(
    ("args", "refusal"),
    [
        ((), "still unruled: tests/test_fmt.py"),
        (("--drop", "tests/nope.py"), "holds no held-back test tests/nope.py"),
    ],
)
def test_ac8_a_ruling_must_cover_every_flagged_test_and_name_real_ones(case_repo, stub_agent, args, refusal):
    case = in_review(case_repo, stub_agent)
    code, said = review(case_repo, case.id, *args)
    assert code == evalcases.STORE_ERROR and refusal in said


def test_ac8_only_a_case_in_review_takes_a_ruling(case_repo):
    case = healthy(case_repo)
    save_case(store_dir(case_repo.path), case)
    assert "is healthy, not in review" in review(case_repo, case.id)[1]
