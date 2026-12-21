# ABOUTME: Tests tracking releases (OLI-489): the pinned reference set, one release row per plugin release, the report
# ABOUTME: against the previous comparable row with its noise rule and exit codes, and the budget a release run stops at.
import argparse
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

import evalcases
import pytest
from casetools import instrument, release, report, store
from casetools.capture import capture
from casetools.sandbox import fix_patch
from casetools.judge import Failed, GateFailed, Solved
from casetools.trial import Session, Trial
from conftest import PLUGIN_ROOT, PlannedAgent, commit

OLDEST = {"version": "0.0.9", "commit": "c" * 40}
OLD = {"version": "0.1.0", "commit": "a" * 40}
MIDDLE = {"version": "0.2.0", "commit": "b" * 40}


@dataclass
class Ready:
    """A project's store with two admitted cases and one in review, and an agent whose trials follow a plan. Case `a`
    is solved only when the agent applies the fix; case `b` passes with nothing done."""

    repo: Path
    folder: Path
    a: store.Case
    b: store.Case
    review: store.Case
    agent: PlannedAgent


@pytest.fixture
def ready(case_repo, planned_agent) -> Ready:
    folder = store.store_dir(case_repo.path)
    found = []
    for fix, state in (
        (case_repo.merge, "admitted"),
        (case_repo.passes_at_start, "admitted"),
        (case_repo.breaks_gate, "review"),
    ):
        case = capture(case_repo.path, fix, "Fix add and give fmt two places.", "issue")
        assert case is not None
        case.state = state
        store.save_case(folder, case)
        found.append(case)
    return Ready(case_repo.path, folder, *found, planned_agent(fix_patch(case_repo.path, found[0])))


def cli(ready: Ready, *args: str) -> tuple[int, str]:
    out = io.StringIO()
    code = evalcases.main(["--repo", str(ready.repo), *args], out)
    return code, out.getvalue()


def pin(ready: Ready, *cases: store.Case) -> None:
    assert cli(ready, "pin", *(case.id for case in cases))[0] == evalcases.OK


def run_release(ready: Ready, plugin: Path, *args: str, budget: str = "100") -> tuple[int, str]:
    return cli(
        ready, "release", "--plugin-dir", str(plugin), "--agent-cmd", ready.agent.command, "--budget", budget, *args
    )


def seed(ready: Ready, of: dict, trials: dict[str, list[tuple[bool, float | None, float]]], **changed) -> dict:
    """Append a release row by hand: per case id, each trial as (solved, cost, seconds). `changed` replaces parts of
    the instrument the row would have been measured with by this store and agent."""
    cases = [case for case in store.load_cases(ready.folder) if case.id in trials]
    (n,) = {len(found) for found in trials.values()}
    made = [
        Trial(
            case_id,
            Solved("") if solved else Failed(GateFailed("Suite", "pytest"), ""),
            session=Session(cost, None, None, "clean"),
            seconds=seconds,
            contaminated=False,
            transcript=None,
        )
        for case_id, found in trials.items()
        for solved, cost, seconds in found
    ]
    settings = instrument.agent_settings([ready.agent.command], None, 1800.0)
    measured = {**instrument.measure(ready.repo, cases, n, settings), **changed}
    row = release.row(report.summarize(cases, made), measured, of, {"version": "0.0.0", "commit": None})
    store.append_history(ready.folder, row)
    return row


def test_oli489_ac7_pinning_records_the_cases_and_listing_shows_them_unchanged(ready):
    code, said = cli(ready, "pinned")
    assert code == evalcases.OK and "no reference set" in said
    code, said = cli(ready, "pin", ready.a.id, ready.b.id, ready.a.id)
    assert code == evalcases.OK and ready.a.id in said and ready.b.id in said
    code, said = cli(ready, "pinned")
    assert code == evalcases.OK
    assert sorted(said.splitlines()) == sorted(f"{case.id}  pinned, unchanged" for case in (ready.a, ready.b))


def test_oli489_ac8_a_case_that_is_not_admitted_cannot_be_pinned(ready):
    pin(ready, ready.a)
    code, said = cli(ready, "pin", ready.b.id, ready.review.id, "no-such-case")
    assert code == evalcases.STORE_ERROR
    assert f"not admitted cases: {', '.join(sorted([ready.review.id, 'no-such-case']))}" in said
    assert "the reference set is unchanged" in said
    assert cli(ready, "pinned")[1].splitlines() == [f"{ready.a.id}  pinned, unchanged"]


def test_oli489_ac9_a_release_run_ignores_cases_admitted_after_the_pin(ready, plugin_checkout):
    ready.b.state = "review"
    store.save_case(ready.folder, ready.b)
    pin(ready, ready.a)
    ready.b.state = "admitted"
    store.save_case(ready.folder, ready.b)
    code, said = run_release(ready, plugin_checkout("0.1.0"), "--n", "1")
    assert code == evalcases.OK and ready.agent.ran() == 1
    (row,) = store.load_history(ready.folder)
    assert row["cases"] == 1 and list(row["by_case"]) == [ready.a.id] and ready.b.id not in said


@pytest.mark.parametrize("state", ["edited since the pin", "no longer admitted", "missing from the store"])
def test_oli489_ac10_a_reference_set_that_no_longer_matches_the_store_is_refused(ready, plugin_checkout, state):
    pin(ready, ready.a, ready.b)
    if state == "edited since the pin":
        ready.a.request = "Fix add another way."
    ready.a.state = "review" if state == "no longer admitted" else "admitted"
    store.save_case(ready.folder, ready.a)
    if state == "missing from the store":
        store.case_path(ready.folder, ready.a.id).unlink()
    code, said = run_release(ready, plugin_checkout("0.1.0"))
    assert code == evalcases.STORE_ERROR and ready.agent.ran() == 0
    assert f"{ready.a.id} is {state}" in said and "pin again" in said and ready.b.id not in said
    assert f"{ready.a.id}  pinned, {state}" in cli(ready, "pinned")[1]


def test_oli489_ac11_a_release_run_needs_a_reference_set(ready, plugin_checkout):
    code, said = run_release(ready, plugin_checkout("0.1.0"))
    assert code == evalcases.STORE_ERROR and "no reference set; pin one first" in said and ready.agent.ran() == 0


def test_oli489_ac12_ac13_a_complete_release_run_appends_one_row_and_is_not_run_again(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.1.0")
    ready.agent.plan("0.5 solve", model="claude-test-1", claude_code="9.9.9")
    code, said = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.OK and ready.agent.ran() == 2
    (row,) = store.load_history(ready.folder)
    assert row["release"] == instrument.version_of(plugin) and row["runner"] == instrument.version_of(PLUGIN_ROOT)
    kept = ("solved_rate", "mean_cost_usd", "cases", "trials", "solved", "contaminated", "timeouts")
    assert [row[name] for name in kept] == [1.0, 0.5, 1, 2, 2, 0, 0]
    assert (row["cost_reported_usd"], row["costs_unknown"]) == (1.0, 0) and row["mean_seconds"] >= 0
    mine = row["by_case"][ready.a.id]
    assert (mine["solved"], mine["n"], mine["trial_costs_usd"]) == (2, 2, [0.5, 0.5]) and len(
        mine["trial_seconds"]
    ) == 2
    assert row["instrument"]["n"] == 2 and row["instrument"]["model"] == "claude-test-1"
    assert f"release row: compost 0.1.0 ({row['release']['commit'][:7]}), 1 cases at n=2" in said
    assert "this row starts a series: there is no earlier row to compare it with" in said
    (saved,) = store.runs(ready.folder)
    assert saved["kind"] == "release" and "incomplete" not in saved and store.last_run(ready.folder) == saved

    code, again = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.OK and ready.agent.ran() == 2
    assert "already recorded: compost 0.1.0" in again and "no trial was run" in again
    assert again.split("release row:")[1] == said.split("release row:")[1]
    assert len(store.load_history(ready.folder)) == 1 and len(store.runs(ready.folder)) == 1


def test_oli489_ac13_another_trial_count_or_another_commit_is_measured_again(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.1.0")
    assert run_release(ready, plugin, "--n", "2")[0] == evalcases.OK and ready.agent.ran() == 2
    # The same commit at another n is another measurement, and so is a later commit that kept the version.
    code, said = run_release(ready, plugin, "--n", "1")
    assert code == evalcases.OK and ready.agent.ran() == 3 and "already recorded" not in said
    commit(plugin, {"README.md": "a commit that leaves the version alone\n"}, "docs")
    code, said = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.OK and ready.agent.ran() == 5 and "already recorded" not in said
    assert len(store.load_history(ready.folder)) == 3


def test_a_plugin_directory_that_is_no_checkout_is_a_release_named_by_its_version(ready, tmp_path):
    pin(ready, ready.a)
    plain = tmp_path / "unpacked"
    (plain / ".claude-plugin").mkdir(parents=True)
    (plain / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": "0.9.0"}))
    code, said = run_release(ready, plain, "--n", "1")
    assert code == evalcases.OK and "release row: compost 0.9.0, 1 cases at n=1" in said
    code, said = run_release(ready, plain, "--n", "1")
    assert code == evalcases.OK and "already recorded: compost 0.9.0 was measured" in said and ready.agent.ran() == 1


def test_a_release_run_is_refused_without_a_plugin_version_or_a_trial_per_case(ready, plugin_checkout, tmp_path):
    pin(ready, ready.a)
    code, said = cli(ready, "release", "--budget", "100", "--agent-cmd", ready.agent.command)
    assert code == evalcases.STORE_ERROR and "needs --plugin-dir" in said
    assert run_release(ready, tmp_path)[0] == evalcases.STORE_ERROR
    code, said = run_release(ready, plugin_checkout("0.1.0"), "--n", "0")
    assert code == evalcases.STORE_ERROR and "--n must be at least 1" in said and ready.agent.ran() == 0


def test_oli489_ac14_ac20_a_drop_beyond_noise_is_a_regression_with_a_stable_title(ready, plugin_checkout):
    pin(ready, ready.a, ready.b)
    plugin = plugin_checkout("0.2.0")
    new = instrument.version_of(plugin)
    solved = [(True, 1.0, 100.0)] * 4
    seed(ready, OLD, {ready.a.id: solved, ready.b.id: solved})
    # The new row comes from trials this run makes: the agent fixes nothing, so case a fails every time.
    ready.agent.plan("1 skip")
    code, said = run_release(ready, plugin, "--n", "4")
    assert code == evalcases.REGRESSION and ready.agent.ran() == 8
    assert len(store.load_history(ready.folder)) == 2
    assert "compared with compost 0.1.0 (aaaaaaa)" in said
    assert "solved rate: 100% (8/8) -> 50% (4/8): regression, past the noise band of 43 points" in said
    compared = said.split("release row:")[1].splitlines()
    assert [line for line in compared if line.startswith("  ")] == [f"  {ready.a.id}: solved 4/4 -> 0/4"]
    assert "cost: mean $1.00 -> $1.00: no rise" in said and "time: mean 100.0s -> " in said
    assert said.count(": regression") == 1
    title = f"title: Eval regression from compost 0.1.0 (aaaaaaa) to compost 0.2.0 ({new['commit'][:7]})"
    assert said.splitlines()[-1] == title
    # Asking again runs nothing and answers the same, so a schedule that fires twice files one issue.
    again, repeated = run_release(ready, plugin, "--n", "4")
    assert again == evalcases.REGRESSION and ready.agent.ran() == 8
    assert repeated.split("release row:")[1] == said.split("release row:")[1]
    assert len(store.load_history(ready.folder)) == 2


def test_oli489_ac15_a_drop_within_noise_is_not_a_regression_and_says_what_it_could_have_named(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.2.0")
    seed(ready, OLD, {ready.a.id: [(True, 1.0, 1.0)] * 9})
    seed(ready, instrument.version_of(plugin), {ready.a.id: [(True, 1.0, 1.0)] * 8 + [(False, 1.0, 1.0)]})
    code, said = run_release(ready, plugin, "--n", "9")
    assert code == evalcases.OK and "title:" not in said
    assert (
        "solved rate: 100% (9/9) -> 89% (8/9): within noise, at this size the smallest drop it could name is to 5/9"
        in said
    )


def test_one_trial_per_case_can_name_no_drop_and_compares_neither_cost_nor_time(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.2.0")
    seed(ready, OLD, {ready.a.id: [(True, 1.0, 1.0)]})
    seed(ready, instrument.version_of(plugin), {ready.a.id: [(False, 9.0, 9.0)]})
    code, said = run_release(ready, plugin, "--n", "1")
    assert code == evalcases.OK
    assert "solved rate: 100% (1/1) -> 0% (0/1): within noise, at this size no drop could be named" in said
    for metric in ("cost", "time"):
        assert f"{metric}: not compared: one trial per case gives no spread to judge a change against" in said


@pytest.mark.parametrize(
    ("metric", "line"),
    [
        ("cost", "cost: mean $2.00 -> $2.50: regression, past the noise band of $0.12"),
        ("time", "time: mean 2.0s -> 2.5s: regression, past the noise band of 0.1s"),
    ],
)
def test_oli489_ac16_a_rise_beyond_the_spread_within_each_case_is_a_regression(ready, plugin_checkout, metric, line):
    pin(ready, ready.a, ready.b)
    plugin = plugin_checkout("0.2.0")

    def trials(rise: float) -> dict:
        # One case sits near 1 and the other near 3. Judged against the spread of all six trials together, the band
        # would be about 1.26 and a rise of 0.5 would pass unseen; within each case the spread is 0.1.
        found = {ready.a.id: [1.0, 1.1, 0.9], ready.b.id: [3.0, 3.1, 2.9]}
        if metric == "cost":
            return {case_id: [(True, value + rise, 1.0) for value in values] for case_id, values in found.items()}
        return {case_id: [(True, 1.0, value + rise) for value in values] for case_id, values in found.items()}

    seed(ready, OLD, trials(0.0))
    seed(ready, instrument.version_of(plugin), trials(0.5))
    code, said = run_release(ready, plugin, "--n", "3")
    assert code == evalcases.REGRESSION and line in said
    assert "solved rate: 100% (6/6) -> 100% (6/6): no drop" in said
    assert said.count(": regression") == 1 and said.splitlines()[-1].startswith("title: Eval regression from")


@pytest.mark.parametrize("missing", ["old", "new"])
def test_oli489_ac17_cost_is_not_compared_when_a_receipt_is_missing(ready, plugin_checkout, missing):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.2.0")
    known, unknown = [(True, 1.0, 1.0), (True, 1.0, 1.0)], [(True, 9.0, 1.0), (True, None, 1.0)]
    seed(ready, OLD, {ready.a.id: unknown if missing == "old" else known})
    seed(ready, instrument.version_of(plugin), {ready.a.id: unknown if missing == "new" else known})
    code, said = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.OK
    assert "cost: not compared: 1 cost unknown" in said and "regression" not in said


def test_a_small_rise_stays_within_noise_and_a_changed_claude_code_version_is_noted(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.2.0")
    seed(ready, OLD, {ready.a.id: [(True, 1.0, 5.0), (True, 1.2, 5.0), (True, 0.8, 5.0)]}, claude_code="2.0.0")
    new = {ready.a.id: [(True, 1.05, 4.0), (True, 1.25, 4.0), (True, 0.85, 4.0)]}
    seed(ready, instrument.version_of(plugin), new, claude_code="2.1.0")
    code, said = run_release(ready, plugin, "--n", "3")
    assert code == evalcases.OK
    assert "cost: mean $1.00 -> $1.05: within noise, inside the noise band of $0.33" in said
    assert "time: mean 5.0s -> 4.0s: no rise" in said
    assert "note: Claude Code 2.0.0 -> 2.1.0" in said


@pytest.mark.parametrize("part", ["scorer digest", "case set", "reported model", "agent settings"])
def test_oli489_ac18_rows_measured_differently_are_not_compared(ready, plugin_checkout, part):
    pin(ready, ready.a)
    changed = {
        "scorer digest": {"scorer": "0" * 64},
        "case set": {"cases": {ready.a.id: "0" * 64}},
        "reported model": {"model": "claude-old"},
        "agent settings": {"agent": {"model": None, "timeout": 60.0, "command": [ready.agent.command]}},
    }[part]
    seed(ready, OLD, {ready.a.id: [(True, 0.01, 0.01)]}, **changed)
    ready.agent.plan("9 skip", model="claude-new" if part == "reported model" else None)
    code, said = run_release(ready, plugin_checkout("0.2.0"), "--n", "1")
    assert code == evalcases.OK and ready.agent.ran() == 1
    assert len(store.load_history(ready.folder)) == 2
    assert f"not comparable with compost 0.1.0 (aaaaaaa): different {part}" in said
    assert "this row starts a new series: no earlier row was measured the same way" in said
    assert "regression" not in said and "compared with" not in said


def test_oli489_ac19_a_row_is_compared_with_the_most_recent_row_measured_the_same_way(ready, plugin_checkout):
    pin(ready, ready.a)
    # Two earlier rows were measured the same way; the older one failed, so a comparison with it would read 0% -> 100%.
    seed(ready, OLDEST, {ready.a.id: [(False, 1.0, 1.0)]})
    seed(ready, OLD, {ready.a.id: [(True, 1.0, 1.0)]})
    seed(ready, MIDDLE, {ready.a.id: [(True, 1.0, 1.0)]}, scorer="0" * 64)
    code, said = run_release(ready, plugin_checkout("0.3.0"), "--n", "1")
    assert code == evalcases.OK and len(store.load_history(ready.folder)) == 4
    lines = said.splitlines()
    skipped = lines.index("not comparable with compost 0.2.0 (bbbbbbb): different scorer digest")
    assert lines[skipped + 1].startswith("compared with compost 0.1.0 (aaaaaaa), measured ")
    assert "solved rate: 100% (1/1) -> 100% (1/1): no drop" in said and "0.0.9" not in said


def test_oli489_ac21_a_checkout_with_uncommitted_changes_is_refused(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.1.0")
    (plugin / "skill.md").write_text("an edit nobody committed\n")
    code, said = run_release(ready, plugin)
    assert code == evalcases.STORE_ERROR and ready.agent.ran() == 0
    assert "uncommitted changes, so the commit would not describe what ran" in said
    assert store.load_history(ready.folder) == [] and store.runs(ready.folder) == []


@pytest.fixture
def three(ready) -> Ready:
    """The same store with all three cases admitted and pinned."""
    ready.review.state = "admitted"
    store.save_case(ready.folder, ready.review)
    pin(ready, ready.a, ready.b, ready.review)
    return ready


def test_oli489_ac22_a_release_run_stops_before_the_trial_that_would_pass_the_budget(three, plugin_checkout):
    three.agent.plan("3 solve")
    code, said = run_release(three, plugin_checkout("0.1.0"), "--n", "1", budget="5")
    assert code == evalcases.INCOMPLETE and three.agent.ran() == 1
    assert "stopped for budget at $5.00: $3.00 reported; 2 of 3 trials not run; no row written" in said
    (saved,) = store.runs(three.folder)
    assert (saved["kind"], saved["incomplete"], saved["budget_usd"]) == ("release", "budget", 5.0)
    assert saved["arms"][""]["trials"] == 1
    assert store.load_history(three.folder) == [] and store.last_run(three.folder) is None


def test_oli489_ac23_a_trial_without_a_cost_receipt_counts_at_the_estimate(three, plugin_checkout):
    three.agent.plan("null solve")
    code, said = run_release(three, plugin_checkout("0.1.0"), "--n", "1", budget="9")
    assert code == evalcases.INCOMPLETE and three.agent.ran() == 2
    expected = "no cost reported; 2 cost unknown, counted at the estimate; 1 of 3 trials not run; no row written"
    assert f"stopped for budget at $9.00: {expected}" in said


def test_oli489_ac24_a_budget_below_the_first_estimate_runs_nothing(three, plugin_checkout):
    code, said = run_release(three, plugin_checkout("0.1.0"), "--n", "1", budget="1")
    assert code == evalcases.STORE_ERROR and three.agent.ran() == 0
    assert "the budget of $1.00 is below the estimate for one trial, $4.00; no trial was run" in said
    assert store.runs(three.folder) == []


def test_oli489_ac25_a_release_that_stopped_for_budget_is_not_started_again_at_the_same_budget(three, plugin_checkout):
    plugin = plugin_checkout("0.1.0")
    three.agent.plan("3 solve")
    assert run_release(three, plugin, "--n", "1", budget="5")[0] == evalcases.INCOMPLETE
    code, said = run_release(three, plugin, "--n", "1", budget="5")
    assert code == evalcases.STORE_ERROR and three.agent.ran() == 1
    assert "stopped for budget at $5.00; raise the budget or pin fewer cases" in said
    # A higher budget starts, and an interrupt during that run does not clear the earlier stop.
    three.agent.plan("3 solve interrupt")
    assert run_release(three, plugin, "--n", "1", budget="8")[0] == evalcases.INTERRUPTED
    assert three.agent.ran() == 1
    three.agent.plan("3 solve")
    assert run_release(three, plugin, "--n", "1", budget="5")[0] == evalcases.STORE_ERROR
    assert three.agent.ran() == 0
    # With fewer cases pinned the same budget covers the run, so it is a different run and may start.
    pin(three, three.a)
    code, said = run_release(three, plugin, "--n", "1", budget="5")
    assert code == evalcases.OK and three.agent.ran() == 1 and len(store.load_history(three.folder)) == 1


def test_oli489_ac26_an_interrupted_release_run_writes_no_row_and_can_start_again(ready, plugin_checkout):
    pin(ready, ready.a)
    plugin = plugin_checkout("0.1.0")
    ready.agent.plan("0.5 solve", "0.5 solve interrupt")
    code, said = run_release(ready, plugin, "--n", "2", budget="10")
    assert code == evalcases.INTERRUPTED and "interrupted" in said
    (saved,) = store.runs(ready.folder)
    assert (saved["kind"], saved["incomplete"]) == ("release", "interrupted")
    assert saved["arms"][""]["cases"][ready.a.id]["trial_costs_usd"] == [0.5]
    assert store.load_history(ready.folder) == []
    ready.agent.plan("0.5 solve")
    code, said = run_release(ready, plugin, "--n", "2", budget="10")
    assert code == evalcases.OK and ready.agent.ran() == 2 and len(store.load_history(ready.folder)) == 1


def test_the_budget_counts_an_unknown_cost_at_the_mean_so_far():
    assert release.counted([None, 2.0, None]) == [4.0, 2.0, 3.0]
    assert release.affordable([2.0, None], 6.0) and not release.affordable([2.0, None], 5.99)
    assert "$2.00 reported; 1 cost unknown, counted at the estimate; 1 of 3" in release.budget_stop([2.0, None], 6, 3)


def test_oli489_ac27_the_eval_cases_reference_says_how_to_schedule_a_release_run():
    doc = (PLUGIN_ROOT / "skills" / "setup" / "references" / "eval-cases.md").read_text()
    section = doc.split("## Track releases on a schedule")[1].split("\n## ")[0]
    commands = next(
        action for action in evalcases.parser()._actions if isinstance(action, argparse._SubParsersAction)
    ).choices
    named = set(re.findall(r"evalcases\.py(?: --repo \S+)? ([a-z]+)", section))
    assert {"pin", "pinned", "release"} <= named <= set(commands)
    for said in ("--budget", "scheduled task", "main", "exits 4", "exits 5", "no code"):
        assert said in section, said
    assert f"exits {evalcases.REGRESSION}" in section and f"exits {evalcases.INCOMPLETE}" in section


@pytest.mark.parametrize(
    ("how", "why"),
    [("silent", "the agent printed no result line"), ("error", "the agent's session ended in an error")],
)
def test_oli489_ac28_a_trial_whose_session_broke_stops_the_run_and_writes_no_row(ready, plugin_checkout, how, why):
    pin(ready, ready.a, ready.b)
    plugin = plugin_checkout("0.1.0")
    ready.agent.plan("0.5 solve", f"0.5 solve {how}")
    code, said = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.INCOMPLETE and ready.agent.ran() == 2
    assert re.search(rf"stopped at a trial of \S+: {why}, and it did not time out; 2 of 4 trials not run", said)
    assert "no row written; transcript: " in said and "release row:" not in said
    assert store.load_history(ready.folder) == []
    (saved,) = store.runs(ready.folder)
    assert (saved["kind"], saved["incomplete"], saved["arms"][""]["trials"]) == ("release", "agent", 2)
    # Nothing was recorded and no budget was the cause, so the same command runs again once the agent works.
    ready.agent.plan("0.5 solve")
    code, said = run_release(ready, plugin, "--n", "2")
    assert code == evalcases.OK and ready.agent.ran() == 4 and len(store.load_history(ready.folder)) == 1


def test_oli489_ac28_a_trial_that_timed_out_is_a_result_and_the_run_goes_on(ready, plugin_checkout):
    pin(ready, ready.a, ready.b)
    ready.agent.plan("0.5 solve slow", "0.5 solve")
    code, said = run_release(ready, plugin_checkout("0.1.0"), "--n", "1", "--timeout", "0.5")
    assert code == evalcases.OK and ready.agent.ran() == 2 and "stopped at a trial" not in said
    (row,) = store.load_history(ready.folder)
    assert (row["trials"], row["solved"], row["timeouts"]) == (2, 1, 1)


@pytest.mark.parametrize("command", ["run", "release"])
def test_oli489_ac29_an_error_partway_keeps_the_trials_already_run(ready, plugin_checkout, monkeypatch, command):
    pin(ready, ready.a)
    real, calls = evalcases.run_trial, []

    def second_fails(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("No space left on device")
        return real(*args, **kwargs)

    monkeypatch.setattr(evalcases, "run_trial", second_fails)
    if command == "release":
        code, said = run_release(ready, plugin_checkout("0.1.0"), "--n", "2")
    else:
        code, said = cli(ready, "run", "--agent-cmd", ready.agent.command, "--case", ready.a.id, "--n", "2")
    assert code == evalcases.STORE_ERROR and "No space left on device" in said
    (saved,) = store.runs(ready.folder)
    assert (saved["incomplete"], saved["arms"][""]["trials"]) == ("error", 1)
    assert store.load_history(ready.folder) == [] and store.last_run(ready.folder) is None
