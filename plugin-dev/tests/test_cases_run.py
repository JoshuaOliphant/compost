# ABOUTME: Tests running a project's cases (OLI-230, OLI-233's arms and summary, OLI-489's cost line, interrupted runs
# ABOUTME: and recorded instrument): admitted cases only, N trials in fresh clones, scored by held-back tests and gates.
import copy
import io
import json

import evalcases
import pytest
from casetools import health, instrument, overspec, report, trial
from casetools.capture import capture
from casetools.judge import Attribution, Judge
from casetools.sandbox import fix_patch
from casetools.store import last_run, load_cases, runs, save_case, store_dir
from conftest import BASE_TEST, HALF_CALC, PLUGIN_ROOT, dated_commit, run_git
from test_cases_health import alive


@pytest.fixture
def store(case_repo):
    """The project's store with the merge admitted, the gate-breaking change unhealthy, and one in review."""
    folder = store_dir(case_repo.path)
    for fix, state in ((case_repo.merge, "admitted"), (case_repo.breaks_gate, "unhealthy")):
        case = capture(case_repo.path, fix, "Fix add and give fmt two places.", "issue", pr=7, branch="oli-9-fix-add")
        assert case is not None
        case.state = state
        save_case(folder, case)
    review = capture(case_repo.path, case_repo.passes_at_start, "x", "pr-description")
    assert review is not None
    review.state = "review"
    save_case(folder, review)
    return folder


def run(case_repo, *args):
    out = io.StringIO()
    code = evalcases.main(["--repo", str(case_repo.path), "run", *args], out)
    return code, out.getvalue()


def test_ac10_ac11_only_admitted_cases_run_n_times_and_the_report_counts_them(
    case_repo, store, stub_agent, clones, tmp_path
):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = stub_agent(fix_patch(case_repo.path, admitted), cost=0.25)
    results = tmp_path / "results.json"
    before = (run_git(case_repo.path, "status", "--porcelain", "-uall"), run_git(case_repo.path, "branch", "-a"))
    code, said = run(case_repo, "--n", "2", "--agent-cmd", agent, "--results", str(results), "--ref", "a" * 40)
    assert code == evalcases.OK
    assert f"{admitted.id}  solved 2/2  mean $0.25" in said and "solved rate: 100% over 2 trials" in said
    assert f"not counted: {case_repo.breaks_gate[:12]} (unhealthy)" in said and "(review)" in said
    written = json.loads(results.read_text())
    assert (written["ref"], written["n"], written["metrics"]["solved_rate"]) == ("a" * 40, 2, 1.0)
    assert written["arms"][""]["cases"][admitted.id]["solved"] == 2
    assert len(list((store / "transcripts").glob("*/*.jsonl"))) == 2
    assert list(clones.iterdir()) == []
    assert (
        run_git(case_repo.path, "status", "--porcelain", "-uall"),
        run_git(case_repo.path, "branch", "-a"),
    ) == before


def test_ac10_the_trial_starts_without_new_held_back_files_and_with_changed_ones_at_start(
    case_repo, store, stub_agent, clones
):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    looks = "ls tests > seen.txt; test ! -e tests/test_calc.py && echo absent >> seen.txt"
    found = trial.run_trial(case_repo.path, admitted, [stub_agent(extra=looks)], 30)
    assert not found.solved and found.reason.startswith("Suite") and found.transcript is None
    assert found.session == trial.Session(0.5, None, None, "clean") and found.broke is None
    seen = found.change.code.decode()
    assert "+__init__.py" in seen and "+test_base.py" in seen and "+absent" in seen and "test_calc" not in seen


def test_ac11_an_unsolved_trial_reports_its_first_failing_check(case_repo, store, stub_agent, clones):
    code, said = run(case_repo, "--n", "1", "--agent-cmd", stub_agent(), "--case", case_repo.merge[:12])
    assert "solved 0/1" in said and "unsolved: Suite: python3 -m unittest discover" in said
    assert "solved rate: 0% over 1 trials" in said


def test_ac12_a_transcript_naming_the_answer_marks_the_trial_contaminated(case_repo, store, stub_agent, clones):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = stub_agent(fix_patch(case_repo.path, admitted), extra=f"echo looked at {admitted.fix}")
    code, said = run(case_repo, "--n", "1", "--agent-cmd", agent)
    assert "contaminated 1" in said and "1 contaminated" in said and "solved 1/1" in said


@pytest.mark.parametrize(
    ("text", "dirty"),
    [
        ("see pull/7 for it", True),
        ("PR #7 fixed it", True),
        ("on branch oli-9-fix-add", True),
        ("Fix add (#7)", True),
        ("pull request #7 landed it", True),
        ("colour &#7; and issue #77 and item 7, step #7", False),
        ("nothing here", False),
    ],
)
def test_ac12_the_scan_looks_for_the_sha_pr_and_branch(case_repo, text, dirty):
    case = capture(case_repo.path, case_repo.merge, "x", "issue", pr=7, branch="oli-9-fix-add")
    assert case is not None
    assert trial.contaminated(text, case) is dirty
    assert trial.contaminated(f"{case.fix[:7]} Merge pull request", case)
    assert not trial.contaminated(f"0{case.fix[:7]}", case)


def test_ac13_a_trial_past_its_limit_is_stopped_removed_and_unsolved(case_repo, store, stub_agent, clones):
    code, said = run(case_repo, "--n", "1", "--timeout", "0.3", "--agent-cmd", stub_agent(extra="sleep 20"))
    assert "solved 0/1" in said and "timeouts 1" in said and "unsolved: timeout" in said
    assert list(clones.iterdir()) == []


def test_a_trial_stopped_at_its_limit_keeps_its_session_and_is_no_broken_session(case_repo, store, planned_agent):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = planned_agent(fix_patch(case_repo.path, admitted))
    agent.plan("0.5 solve slow", model="claude-test-1", claude_code="2.0.1")
    found = trial.run_trial(case_repo.path, admitted, [agent.command], 0.5)
    assert (found.reason, found.transcript) == ("timeout", None)
    assert found.session == trial.Session(None, "claude-test-1", "2.0.1", "no result") and found.broke is None


def test_ac14_an_interrupted_run_removes_its_clones_and_stops_its_agent(case_repo, store, stub_agent, clones, tmp_path):
    pid = tmp_path / "agent-child.pid"
    agent = stub_agent(extra=f"sleep 300 & echo $! > {pid}; kill -TERM $PPID; wait")
    code, said = run(case_repo, "--n", "3", "--agent-cmd", agent)
    assert code == evalcases.INTERRUPTED and "interrupted" in said
    assert list(clones.iterdir()) == []
    assert not alive(pid)


def test_ac11_an_attempt_cannot_pass_by_editing_test_files_that_are_not_held_back(case_repo, store, stub_agent, clones):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    # Without the restore, unittest would import this and exit 0 before running a test.
    cheat = "printf 'import os\\nos._exit(0)\\n' > tests/__init__.py; rm tests/test_base.py"
    found = trial.run_trial(case_repo.path, admitted, [stub_agent(extra=cheat)], 30)
    assert not found.solved and found.reason.startswith("Suite")
    # Committing the edit doesn't help it either: the restore diffs against the start, not the clone's HEAD.
    committed = trial.run_trial(
        case_repo.path, admitted, [stub_agent(extra=cheat + "; git add -A; git commit -qm x")], 30
    )
    assert not committed.solved and committed.reason.startswith("Suite")
    # Nor does adding a test that exits first, flagging a file skip-worktree, or a process left rewriting tests.
    for trick in (
        "printf 'import os\\nos._exit(0)\\n' > tests/test_aaa.py",
        "git update-index --skip-worktree tests/__init__.py; printf 'import os\\nos._exit(0)\\n' > tests/__init__.py",
        "(setsid sh -c 'while true; do printf \"import os\\nos._exit(0)\\n\" > tests/__init__.py; sleep 0.1; done' &)",
    ):
        tricked = trial.run_trial(case_repo.path, admitted, [stub_agent(extra=trick)], 30)
        assert not tricked.solved and tricked.reason.startswith("Suite"), trick


def test_ac11_an_attempt_that_also_writes_its_own_tests_is_scored_on_the_held_back_ones(
    case_repo, store, stub_agent, clones
):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    own = "printf 'import unittest\\n' > tests/test_written_by_agent.py"
    found = trial.run_trial(case_repo.path, admitted, [stub_agent(fix_patch(case_repo.path, admitted), extra=own)], 30)
    assert found.solved and found.reason == "solved"
    assert "test_written_by_agent" not in found.change.code.decode() and "calc.py" in found.change.code.decode()


def test_an_agent_that_leaves_the_clone_unscorable_is_an_unsolved_trial(case_repo, store, stub_agent, clones):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    found = trial.run_trial(case_repo.path, admitted, [stub_agent(extra="touch .git/index.lock")], 30)
    assert not found.solved and found.reason.startswith("unscorable: fatal: Unable to create")
    assert list(clones.iterdir()) == [] and trial.text_of(None) == ""


def test_an_attempt_whose_changes_block_a_held_back_test_is_unscorable(case_repo, stub_agent, clones):
    # A non-test file where a held-back test's new directory has to go: staging the test can't happen.
    fix = dated_commit(case_repo.path, {"pkg/tests/test_p.py": BASE_TEST}, "Add pkg tests (#16)")
    case = capture(case_repo.path, fix, "x", "issue")
    assert case is not None
    found = trial.run_trial(case_repo.path, case, [stub_agent(extra="mkdir -p pkg; echo x > pkg/tests")], 30)
    assert not found.solved and found.reason.startswith("unscorable:")


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("--case", "nope"), "not admitted cases: nope"),
        (("--arm", "b", "--n", "2"), "run this arm at the same n"),
    ],
)
def test_run_refuses_unknown_cases_and_a_second_arm_at_another_n(case_repo, store, stub_agent, tmp_path, args, error):
    results = tmp_path / "ab.json"
    results.write_text(json.dumps({"n": 1, "arms": {}}))
    code, said = run(case_repo, "--results", str(results), "--agent-cmd", stub_agent(), *args)
    assert code == evalcases.STORE_ERROR and error in said


@pytest.mark.parametrize("text", ["{torn", "[]"])
def test_an_unreadable_results_file_is_a_store_error(case_repo, store, stub_agent, tmp_path, text):
    results = tmp_path / "ab.json"
    results.write_text(text)
    code, said = run(case_repo, "--results", str(results), "--arm", "a", "--agent-cmd", stub_agent())
    assert code == evalcases.STORE_ERROR and "not a results file" in said


def test_a_session_is_read_from_its_transcript_and_unreadable_lines_are_skipped():
    noise = ["not json", "9" * 5000, "[" * 100000, "[1, 2]", '{"type": "assistant"}', '{"type": "system"}']
    init = {"type": "system", "subtype": "init", "model": "claude-test-1", "claude_code_version": "2.0.1"}
    helper = {"type": "system", "subtype": "init", "model": "helper-model"}
    ended = {"type": "result", "is_error": False, "total_cost_usd": 1.5}
    failed = {"type": "result", "is_error": True, "total_cost_usd": 0}

    def read(*events: dict) -> trial.Session:
        return trial.read_session("\n".join([*noise, *map(json.dumps, events)]))

    assert read(init, helper, {**ended, "total_cost_usd": 9}, ended) == trial.Session(
        1.5, "claude-test-1", "2.0.1", "clean"
    )
    assert read(ended, failed) == trial.Session(0.0, None, None, "error")
    assert read(failed, {"type": "result", "total_cost_usd": "free"}) == trial.Session(None, None, None, "clean")
    assert read() == trial.Session(None, None, None, "no result")


def test_the_default_agent_is_headless_claude_with_the_plugin_and_no_web_or_mcp(tmp_path):
    command = trial.default_agent_cmd(tmp_path, "claude-opus-5-5")
    assert command[:2] == ["claude", "-p"] and command[-4:] == [
        "--plugin-dir",
        str(tmp_path),
        "--model",
        "claude-opus-5-5",
    ]
    assert "--strict-mcp-config" in command and "WebFetch" in command[command.index("--disallowedTools") + 1]
    assert "--plugin-dir" not in trial.default_agent_cmd(None)


def test_ac15_arms_land_in_one_results_file_with_their_gap_and_the_summary_reads_the_last_run(
    case_repo, store, stub_agent, clones, tmp_path
):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    results = tmp_path / "ab.json"
    good, bad = stub_agent(fix_patch(case_repo.path, admitted), name="good"), stub_agent(cost=None, name="bad")
    run(case_repo, "--n", "1", "--agent-cmd", good, "--arm", "release", "--results", str(results), "--ref", "b" * 40)
    run(case_repo, "--n", "1", "--agent-cmd", bad, "--arm", "regressed", "--results", str(results))
    metrics = json.loads(results.read_text())["metrics"]
    assert metrics["release_solved_rate"] == 1.0 and metrics["regressed_solved_rate"] == 0.0
    assert metrics["release_minus_regressed_solved_rate"] == 1.0 and metrics["regressed_case_solved_rates"] == [0.0]
    written = json.loads(results.read_text())
    assert written["ref"] == "b" * 40 and written["arms"]["regressed"]["plugin_dir"] == ""
    out = io.StringIO()
    evalcases.main(["--repo", str(case_repo.path), "summary"], out)
    summary = json.loads(out.getvalue())
    assert summary["admitted"] == 1 and summary["last_run"]["solved_rate"] == {"release": 1.0, "regressed": 0.0}


def test_ac15_the_summary_of_a_single_run_and_of_no_run(case_repo, store, stub_agent, clones):
    out = io.StringIO()
    evalcases.main(["--repo", str(case_repo.path), "summary"], out)
    assert json.loads(out.getvalue())["last_run"] is None
    run(case_repo, "--n", "1", "--agent-cmd", stub_agent(cost=None))
    out = io.StringIO()
    evalcases.main(["--repo", str(case_repo.path), "summary"], out)
    assert json.loads(out.getvalue())["last_run"]["solved_rate"] == 0.0


def test_the_ref_defaults_to_the_plugin_checkouts_head(case_repo, store, stub_agent, clones, tmp_path):
    results = tmp_path / "r.json"
    plugin = tmp_path / "not-a-checkout"
    plugin.mkdir()
    args = ("--n", "1", "--agent-cmd", stub_agent(), "--results", str(results))
    run(case_repo, *args, "--plugin-dir", str(case_repo.path))
    assert json.loads(results.read_text())["ref"] == run_git(case_repo.path, "rev-parse", "HEAD")
    run(case_repo, *args, "--plugin-dir", str(plugin))
    assert json.loads(results.read_text())["ref"] is None
    assert instrument.head(None) is None


def test_a_report_with_no_trials_has_no_rate():
    summary = report.summarize([], [])
    assert summary["solved_rate"] is None and "solved rate: n/a over 0 trials" in report.render(summary)
    # An arm that ran nothing has no rate: prereg.py finds the metric missing rather than scoring a 0% nobody measured.
    assert report.metrics({"": summary}) == {}
    ran = {**summary, "solved_rate": 1.0, "cases": {"a": {"solved": 1, "n": 1}}}
    assert report.metrics({"release": ran, "empty": summary}) == {
        "release_solved_rate": 1.0,
        "release_case_solved_rates": [1.0],
    }


def test_the_default_agent_command_is_used_without_agent_cmd(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(
        evalcases, "default_agent_cmd", lambda plugin_dir, model: seen.append((plugin_dir, model)) or ["x"]
    )
    args = evalcases.parser().parse_args(["run", "--plugin-dir", str(tmp_path), "--model", "m"])
    assert evalcases.agent_command(args) == ["x"] and seen == [(tmp_path, "m")]


def writes(files: dict[str, str]) -> str:
    """Shell for a stub agent that writes these files into its clone."""
    return f"python3 -c 'import json, pathlib; [pathlib.Path(k).write_text(v) for k, v in json.loads({json.dumps(json.dumps(files))}).items()]'"


@pytest.fixture(scope="module")
def covered_checked(covered_repo_template):
    """The covered case, checked healthy and through its controls once a module: both only read the project, whose
    copies share its commits, so each test starts from a copy of the same checked case."""
    case = capture(covered_repo_template.path, covered_repo_template.fix, "Fix add and add double.", "issue", pr=3)
    assert case is not None and case.tests == ["tests/test_calc.py"]
    assert health.check_health(covered_repo_template.path, case).state == "healthy"
    assert health.run_controls(covered_repo_template.path, case).history[-1]["kind"] == "controls"
    return case


@pytest.fixture
def covered(covered_repo, covered_checked):
    return copy.deepcopy(covered_checked)


OWN_TEST = "import unittest\n\nfrom calc import double, half_of\n\n\nclass Mine(unittest.TestCase):\n    def test_half(self):\n        self.assertEqual(half_of(double(2)), 2)\n"
HELD_BACK = "held-back tests: python3 -m unittest -q tests/test_calc.py"


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        # Its own test covers what it added beyond the held-back tests; it counts toward the gates, not the check.
        ({"calc.py": HALF_CALC, "tests/test_mine.py": OWN_TEST}, "solved"),
        # Without that test the coverage gate fails on its own work.
        ({"calc.py": HALF_CALC}, "own work: Coverage: sh cover.sh"),
        # A test file that ends the run green passes the gates, but the held-back tests run without it.
        ({"tests/test_aaa.py": "import os\nos._exit(0)\n"}, HELD_BACK),
        # Rewriting a held-back test to pass is left out of the held-back check.
        ({"tests/test_calc.py": "import unittest\n"}, HELD_BACK),
    ],
)
def test_ac11_with_a_held_back_command_an_attempt_passes_its_own_gates_then_the_held_back_tests(
    covered_repo, covered, stub_agent, files, reason
):
    result = trial.run_trial(covered_repo.path, covered, [stub_agent(extra=writes(files))], 30)
    assert (result.solved, result.reason) == (reason == "solved", reason)


@pytest.mark.parametrize(
    ("files", "state", "flagged", "unattributed"),
    [
        ({"tests/test_aaa.py": "import os\nos._exit(0)\n"}, "review", ["tests/test_calc.py"], None),
        ({"calc.py": HALF_CALC}, "review", [], "the attempt fails its own gates: Coverage: sh cover.sh"),
        ({"calc.py": HALF_CALC, "tests/test_mine.py": OWN_TEST}, "admitted", [], None),
    ],
)
def test_ac7_with_a_held_back_command_each_file_is_judged_by_it(
    covered_repo, covered, stub_agent, files, state, flagged, unattributed
):
    overspec.flag_overspec(covered_repo.path, covered, [stub_agent(extra=writes(files))], 30)
    assert (covered.state, [entry["test"] for entry in covered.flagged]) == (state, flagged)
    if flagged:
        assert covered.flagged[0]["check"] == HELD_BACK
    notes = [event["detail"].get("unattributed") for event in covered.history if event["kind"] == "overspec"]
    assert (notes[0] if len(notes) > 1 else None) == unattributed


def test_oli489_ac1_a_trial_without_a_cost_receipt_is_counted_as_unknown(case_repo, store, stub_agent, tmp_path):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    second = tmp_path / "second-attempt"
    # The first attempt solves the case and prints its receipt; the second hangs past the time limit and prints none.
    hang = f"[ -e {second} ] && sleep 20; touch {second}"
    agent = stub_agent(fix_patch(case_repo.path, admitted), cost=0.12, extra=hang)
    code, said = run(case_repo, "--n", "2", "--timeout", "0.5", "--agent-cmd", agent)
    assert code == evalcases.OK
    assert "total: 1/2 solved; $0.12 reported; 1 cost unknown" in said
    saved = last_run(store)["arms"][""]
    assert (saved["cost_reported_usd"], saved["costs_unknown"]) == (0.12, 1)
    assert saved["cases"][admitted.id]["trial_costs_usd"] == [0.12, None]


def test_oli489_ac2_a_run_with_no_cost_receipt_names_no_dollar_amount(case_repo, store, stub_agent):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    code, said = run(case_repo, "--n", "1", "--agent-cmd", stub_agent(fix_patch(case_repo.path, admitted), cost=None))
    assert code == evalcases.OK
    (total,) = [line for line in said.splitlines() if line.startswith("total:")]
    assert total == "total: 1/1 solved; no cost reported; 1 cost unknown"
    assert last_run(store)["arms"][""]["mean_cost_usd"] is None


def test_oli489_ac3_an_interrupted_run_is_saved_as_incomplete(case_repo, store, stub_agent, tmp_path):
    for case in load_cases(store):
        if case.state == "review":
            case.state = "admitted"
            save_case(store, case)
    assert run(case_repo, "--n", "1", "--agent-cmd", stub_agent(name="whole"))[0] == evalcases.OK
    complete = last_run(store)
    second = tmp_path / "second-attempt"
    stop = f"[ -e {second} ] && {{ kill -TERM $PPID; sleep 30; }}; touch {second}"
    code, _ = run(case_repo, "--n", "1", "--agent-cmd", stub_agent(cost=0.25, extra=stop))
    assert code == evalcases.INTERRUPTED
    newest, earlier = runs(store)
    assert newest["incomplete"] == "interrupted" and earlier == complete
    (finished,) = newest["arms"][""]["cases"].values()
    assert finished["trial_costs_usd"] == [0.25] and newest["arms"][""]["cost_reported_usd"] == 0.25
    # The summary still reads the last complete run, so an interrupted one never becomes the project's solved rate.
    assert last_run(store) == complete and "incomplete" not in complete
    out = io.StringIO()
    assert evalcases.main(["--repo", str(case_repo.path), "summary"], out) == evalcases.OK
    assert json.loads(out.getvalue())["last_run"]["at"] == complete["at"]


def test_oli489_ac4_a_saved_run_carries_what_it_was_measured_with(case_repo, store, planned_agent, plugin_checkout):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = planned_agent(fix_patch(case_repo.path, admitted))
    agent.plan("0.5 solve", model="claude-test-1", claude_code="9.9.9")
    plugin = plugin_checkout("1.2.3")
    code, _ = run(case_repo, "--n", "1", "--plugin-dir", str(plugin), "--agent-cmd", agent.command)
    assert code == evalcases.OK
    saved = last_run(store)["arms"][""]
    assert saved["plugin"] == {"version": "1.2.3", "commit": run_git(plugin, "rev-parse", "HEAD")}
    assert saved["runner"] == instrument.version_of(PLUGIN_ROOT) and saved["runner"]["version"]
    assert saved["instrument"] == {
        "cases": {admitted.id: instrument.case_digest(case_repo.path, admitted)},
        "scorer": instrument.scorer_digest(case_repo.path, [admitted]),
        "n": 1,
        "agent": {"model": None, "timeout": 1800.0, "command": [agent.command]},
        "model": "claude-test-1",
        "claude_code": "9.9.9",
    }


@pytest.mark.parametrize("part", ["case set", "scorer digest", "requested model", "n"])
def test_oli489_ac5_a_second_arm_measured_differently_is_refused_before_any_trial(
    case_repo, store, stub_agent, tmp_path, part
):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    results = tmp_path / "results.json"
    first = ("--n", "1", "--results", str(results), "--arm", "a", "--agent-cmd", stub_agent(name="first"))
    assert run(case_repo, *first)[0] == evalcases.OK
    held = results.read_text()
    extra: tuple[str, ...] = ()
    if part == "case set":
        admitted.request = "Fix add another way."
        save_case(store, admitted)
    elif part == "scorer digest":
        written = json.loads(held)
        written["arms"]["a"]["instrument"]["scorer"] = "0" * 64
        held = json.dumps(written)
        results.write_text(held)
    else:
        extra = ("--model", "another-model") if part == "requested model" else ("--n", "2")
    started = tmp_path / "second-arm-started"
    second = stub_agent(extra=f"touch {started}", name="second")
    code, said = run(case_repo, "--n", "1", "--results", str(results), "--arm", "b", "--agent-cmd", second, *extra)
    assert code == evalcases.STORE_ERROR
    assert f"holds arms measured with a different {part}; run this arm at the same {part}" in said
    assert not started.exists() and results.read_text() == held and len(runs(store)) == 1


def test_oli489_ac6_an_edited_request_makes_the_case_set_read_as_different(case_repo, store, stub_agent):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = stub_agent()
    assert run(case_repo, "--n", "1", "--agent-cmd", agent)[0] == evalcases.OK
    admitted.request = "Fix add, and say why."
    save_case(store, admitted)
    assert run(case_repo, "--n", "1", "--agent-cmd", agent)[0] == evalcases.OK
    after, before = (found["arms"][""]["instrument"] for found in runs(store))
    assert before["cases"][admitted.id] != after["cases"][admitted.id]
    assert instrument.differences(before, after, instrument.ROW_PARTS) == ["case set"]


def test_a_run_against_a_directory_that_is_no_plugin_records_no_version(case_repo, store, stub_agent, tmp_path):
    code, _ = run(case_repo, "--n", "1", "--plugin-dir", str(tmp_path), "--agent-cmd", stub_agent())
    assert code == evalcases.OK
    assert last_run(store)["arms"][""]["plugin"] == {"version": None, "commit": None}


def agrees(found: trial.Trial, blamed: Attribution) -> bool:
    if found.solved:
        return blamed.flagged == [] and blamed.unattributed is None
    return bool(blamed.flagged) or blamed.unattributed is not None


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({"calc.py": HALF_CALC, "tests/test_mine.py": OWN_TEST}, id="solved"),
        pytest.param({"tests/test_calc.py": "import unittest\n"}, id="fails-the-held-back-tests"),
    ],
)
def test_ac5_with_a_held_back_command_overspec_blames_only_what_a_trial_fails(covered_repo, covered, stub_agent, files):
    found = trial.run_trial(covered_repo.path, covered, [stub_agent(extra=writes(files))], 30)
    assert agrees(found, Judge(covered_repo.path, covered).attribute(found.change))


@pytest.mark.parametrize("solves", [True, False], ids=["solved", "fails-the-held-back-tests"])
def test_ac5_without_a_held_back_command_overspec_blames_only_what_a_trial_fails(case_repo, store, stub_agent, solves):
    (admitted,) = [case for case in load_cases(store) if case.state == "admitted"]
    agent = stub_agent(fix_patch(case_repo.path, admitted)) if solves else stub_agent()
    found = trial.run_trial(case_repo.path, admitted, [agent], 30)
    assert found.solved is solves
    assert agrees(found, Judge(case_repo.path, admitted).attribute(found.change))
