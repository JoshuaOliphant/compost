# ABOUTME: Tests the health check and grader controls (OLI-229): a case counts only when the fix passes its held-back
# ABOUTME: tests and gates and the start fails them, in single-history clones that never expose the fix or touch the project.
import io
import os
import signal
import subprocess
import time
from pathlib import Path

import evalcases
import pytest
from casetools import gates, health, sandbox
from casetools import score as score_module
from casetools.capture import capture
from casetools.score import run_command, score
from casetools.store import load_case, store_dir
from conftest import BASE_TEST, MORE_TEST, dated_commit, run_git


def captured(case_repo, fix):
    case = capture(case_repo.path, fix, "Fix it.", "issue")
    assert case is not None
    return case


def test_the_gates_are_the_rows_of_testing_md_with_a_command(case_repo):
    assert gates.gate_commands(case_repo.path, case_repo.merge) == [
        gates.Gate("Suite", "python3 -m unittest discover -q -s tests -t ."),
        gates.Gate("Lint", "test ! -e BROKEN"),
    ]
    assert gates.setup_commands(case_repo.path, case_repo.merge) == []


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("| Suite | `pytest -q \\|\\| exit 1` | passing |", [gates.Gate("Suite", "pytest -q || exit 1")]),
        ("| Types | `ty check` | broken: 3 errors |", []),
        ("| Lint | `ruff check .` |", [gates.Gate("Lint", "ruff check .")]),
        ("```\n| Fake | `rm -rf /` | passing |\n```", []),
    ],
)
def test_gate_rows_keep_escaped_pipes_and_skip_broken_rows_and_fenced_examples(case_repo, table, expected):
    doc = f"## Gates\n\n| Gate | Command | Status |\n|---|---|---|\n{table}\n\n```\n## Not a heading\n```\n"
    (case_repo.path / "docs/agents/testing.md").write_text(doc + "~~~\nSetup: `make all`\n~~~\n")
    assert gates.gate_commands(case_repo.path, "f" * 40) == expected
    assert gates.setup_commands(case_repo.path, "f" * 40) == []


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        ("````\n```\n| Fake | `x` | passing |\n```\n````\n| Real | `y` | passing |\n", ["y"]),
        ("```x``` is inline code\n| Real | `y` | passing |\n", ["y"]),
        ("~~~\n| Fake | `x` | passing |\n", []),
    ],
)
def test_fences_open_and_close_the_way_commonmark_reads_them(case_repo, doc, expected):
    (case_repo.path / "docs/agents/testing.md").write_text(f"## Gates\n\n{doc}")
    assert [gate.command for gate in gates.gate_commands(case_repo.path, "f" * 40)] == expected


def test_a_commit_without_testing_md_reads_the_working_trees(case_repo):
    first = run_git(case_repo.path, "rev-list", "--max-parents=0", "HEAD")
    run_git(case_repo.path, "rm", "-q", "--cached", "docs/agents/testing.md")
    assert gates.gate_commands(case_repo.path, "f" * 40) == gates.gate_commands(case_repo.path, first)
    (case_repo.path / "docs/agents/testing.md").unlink()
    assert gates.gate_commands(case_repo.path, "f" * 40) == []


def test_the_setup_line_names_each_command_in_backticks(case_repo, tmp_path):
    doc = "## Run\n\n- Setup: `uv sync --group dev`, then `npm ci`.\nSetup: none\n"
    (case_repo.path / "docs/agents/testing.md").write_text(doc)
    assert gates.setup_commands(case_repo.path, "f" * 40) == ["uv sync --group dev", "npm ci"]


def test_the_held_back_command_is_the_commits_else_the_working_trees(case_repo):
    doc = case_repo.path / "docs/agents/testing.md"
    assert gates.held_back_command(case_repo.path, case_repo.merge) is None
    doc.write_text("Held-back tests: `pytest` has no placeholder\n```\nHeld-back tests: `fake {tests}`\n```\n")
    assert gates.held_back_command(case_repo.path, case_repo.merge) is None
    # A case captured before the line was added uses today's; the fix control proves it runs at that commit.
    doc.write_text("- Held-back tests: `uv run pytest --no-cov {tests}`, alone.\n")
    assert gates.held_back_command(case_repo.path, case_repo.merge) == "uv run pytest --no-cov {tests}"


def test_ac12_a_clone_holds_only_the_starts_history_and_nothing_pointing_back(case_repo):
    case = captured(case_repo, case_repo.merge)
    refs_before = run_git(case_repo.path, "for-each-ref")
    with sandbox.clone_at(case_repo.path, case.start) as clone:
        missing = subprocess.run(["git", "-C", str(clone), "cat-file", "-e", case.fix], capture_output=True)
        assert missing.returncode != 0
        assert run_git(clone, "rev-parse", "HEAD") == case.start and clone.name == "calc"
        assert run_git(clone, "remote") == "" and not (clone / ".git" / "FETCH_HEAD").exists()
        assert str(case_repo.path) not in (clone / ".git" / "config").read_text()
        assert store_dir(case_repo.path) not in [clone, *clone.parents]
        held = clone.parent
    assert not held.exists()
    assert run_git(case_repo.path, "for-each-ref") == refs_before


def test_a_clone_is_removed_when_its_block_raises(case_repo):
    with pytest.raises(RuntimeError), sandbox.clone_at(case_repo.path, "HEAD") as clone:
        (clone / "readonly").mkdir()
        (clone / "readonly" / "f").write_text("x")
        (clone / "readonly").chmod(0o500)
        raise RuntimeError
    assert not clone.parent.exists()


def test_ac5_a_discriminating_case_turns_healthy_and_passes_its_controls(case_repo):
    case = health.check_health(case_repo.path, captured(case_repo, case_repo.merge))
    assert case.state == "healthy" and case.history[-1]["detail"]["start_fails"].startswith("Suite")
    health.run_controls(case_repo.path, case)
    assert case.state == "healthy"
    assert case.history[-1] == {**case.history[-1], "kind": "controls"}
    assert len(case.history[-1]["detail"]["passed"]) == 3


@pytest.mark.parametrize(
    ("change", "side", "check"),
    [
        ("passes_at_start", "start", "the held-back tests pass without the fix"),
        ("breaks_gate", "fix", "Lint: test ! -e BROKEN"),
    ],
)
def test_ac6_an_unhealthy_case_records_the_failing_side_and_output(case_repo, change, side, check):
    case = health.check_health(case_repo.path, captured(case_repo, getattr(case_repo, change)))
    assert case.state == "unhealthy"
    assert {key: case.history[-1]["detail"][key] for key in ("side", "check")} == {"side": side, "check": check}
    assert "tail" in case.history[-1]["detail"]


def test_ac5_ac6_a_start_that_fails_a_gate_without_the_held_back_tests_is_unhealthy(case_repo):
    # The start (the gate-breaking change) fails Lint on its own; the fix removes BROKEN and adds a test that already
    # passes there, so the held-back test is not what fails the start.
    (case_repo.path / "BROKEN").unlink()
    fix = dated_commit(case_repo.path, {"tests/test_extra.py": MORE_TEST}, "Fix lint, cover add (#12)")
    case = health.check_health(case_repo.path, captured(case_repo, fix))
    assert case.state == "unhealthy" and case.history[-1]["detail"]["side"] == "start"
    assert case.history[-1]["detail"]["check"] == "the start fails without the held-back tests: Lint: test ! -e BROKEN"


def test_ac5_a_fix_that_changes_an_existing_support_file_stays_healthy(case_repo):
    # The bare start keeps the start's own tests/support.py; deleting it would break test_calc and blame the case.
    (case_repo.path / "BROKEN").unlink()
    dated_commit(case_repo.path, {}, "Fix lint (#14)")
    calc = (case_repo.path / "calc.py").read_text() + "\n\ndef sub(a, b):\n    return a - b\n"
    sub_test = (
        "import unittest\n\nfrom calc import sub\nfrom tests.support import SIX\n\n\n"
        "class Sub(unittest.TestCase):\n    def test_sub(self):\n        self.assertEqual(sub(SIX, 1), 5)\n"
    )
    files = {"calc.py": calc, "tests/support.py": "FIVE = 5\nSIX = 6\n", "tests/test_sub.py": sub_test}
    case = health.check_health(
        case_repo.path, captured(case_repo, dated_commit(case_repo.path, files, "Add sub (#15)"))
    )
    assert case.tests == ["tests/support.py", "tests/test_sub.py"]
    assert case.state == "healthy", case.history[-1]["detail"]
    with sandbox.clone_at(case_repo.path, case.start) as clone:
        sandbox.stage_tests(clone, case_repo.path, case, only=["tests/test_sub.py"])
        # Attribution removes the held-back files left out, so no start copy of one fails a correct attempt.
        assert not (clone / "tests/support.py").exists() and (clone / "tests/test_sub.py").exists()


def test_ac6_a_case_with_no_held_back_tests_left_is_unhealthy(case_repo):
    case = captured(case_repo, case_repo.merge)
    case.tests = []
    assert health.check_health(case_repo.path, case).history[-1]["detail"]["check"] == "no held-back tests left"


def test_ac9_a_control_that_scores_wrong_names_itself(case_repo, monkeypatch):
    case = captured(case_repo, case_repo.merge)
    case.state = "admitted"
    monkeypatch.setattr(health, "fix_patch", lambda repo, case, tests=False: b"")
    health.run_controls(case_repo.path, case)
    assert case.state == "unhealthy"
    assert {k: case.history[-1]["detail"][k] for k in ("control", "expected")} == {
        "control": "fix",
        "expected": "solved",
    }


def test_ac9_the_scorer_refuses_held_back_tests_removed_after_staging(case_repo):
    case = captured(case_repo, case_repo.merge)
    found = health.scored(
        case_repo.path, case, case.start, sandbox.fix_patch(case_repo.path, case), tamper=health.delete_first_test(case)
    )
    assert (found.solved, found.first_failure) == (False, "held-back tests altered: tests/support.py")


def test_ac9_a_grader_that_misses_tampering_is_caught_by_the_control(case_repo, monkeypatch):
    case = captured(case_repo, case_repo.merge)
    monkeypatch.setattr(health, "delete_first_test", lambda case: lambda clone: None)
    health.run_controls(case_repo.path, case)
    assert case.history[-1]["detail"]["control"] == "fix with a held-back test deleted"


def test_the_fix_patch_leaves_out_the_held_back_tests(case_repo):
    patch = sandbox.fix_patch(case_repo.path, captured(case_repo, case_repo.merge)).decode()
    assert "calc.py" in patch and "tests/" not in patch


def test_scoring_stops_at_a_failing_setup_step_and_without_gates(case_repo):
    case = captured(case_repo, case_repo.merge)
    doc = (case_repo.path / "docs/agents/testing.md").read_text() + "\nSetup: `exit 4`\n"
    with sandbox.clone_at(case_repo.path, case.fix) as clone:
        assert score(clone, case_repo.path, case, []).first_failure.startswith("no gates")
        case.fix = dated_commit(case_repo.path, {"docs/agents/testing.md": doc}, "add a setup step")
        scored = score(clone, case_repo.path, case, [gates.Gate("x", "true")], only=[])
        assert scored.first_failure == "setup: exit 4"
    run_git(case_repo.path, "rm", "-q", "--cached", "docs/agents/testing.md")
    assert gates.setup_commands(case_repo.path, "f" * 40) == ["exit 4"]


def alive(pid_file: Path) -> bool:
    """Whether the process whose pid the file holds still runs (a zombie waiting to be reaped counts as gone)."""
    state = subprocess.run(["ps", "-o", "stat=", "-p", pid_file.read_text().strip()], capture_output=True, text=True)
    return state.stdout.strip() not in ("", "Z") and not state.stdout.startswith("Z")


def test_a_command_past_its_limit_fails_with_a_note_and_takes_its_children_with_it(tmp_path):
    pid = tmp_path / "child.pid"
    passed, tail = run_command(f"sleep 300 & echo $! > {pid}; echo started; wait", tmp_path, timeout=0.5)
    assert not passed and "started" in tail and "timed out after 0.5s" in tail
    assert not alive(pid)


def test_an_interrupted_command_takes_its_children_with_it(tmp_path):
    pid = tmp_path / "child.pid"

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, interrupt)
    signal.setitimer(signal.ITIMER_REAL, 0.5)
    try:
        with pytest.raises(KeyboardInterrupt):
            run_command(f"sleep 300 & echo $! > {pid}; wait", tmp_path, timeout=30)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    assert not alive(pid)


DETACHED = (
    "import os, sys, time\n"
    "os.setsid()\n"
    "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
    "time.sleep(float(sys.argv[2]))\n"
    "open('late.txt', 'w').write('written after the clone was removed')\n"
)


def test_a_descendant_that_left_the_group_does_not_hang_the_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(score_module, "STOP_WAIT", 0.1)
    pid = tmp_path / "detached.pid"
    (tmp_path / "detach.py").write_text(DETACHED)
    # The command says it is waiting only once the descendant has left the group, so the timeout always meets one.
    detached = (
        f"python3 detach.py {pid} 30 & while [ ! -s {pid} ]; do sleep 0.01; done; echo waiting on port; sleep 300"
    )
    try:
        passed, tail = run_command(detached, tmp_path, timeout=0.5)
        assert not passed and "waiting on port" in tail and tail.endswith("[timed out after 0.5s]")
    finally:
        os.kill(int(pid.read_text()), signal.SIGKILL)


def test_a_clone_is_removed_with_what_still_works_in_it(case_repo, tmp_path, real_lsof, monkeypatch):
    monkeypatch.setattr(sandbox, "SETTLE", 0.05)
    pid = tmp_path / "detached.pid"
    (tmp_path / "detach.py").write_text(DETACHED)
    with sandbox.clone_at(case_repo.path, case_repo.merge) as clone:
        subprocess.Popen(["python3", str(tmp_path / "detach.py"), str(pid), "1"], cwd=clone)
        for _ in range(50):
            if pid.exists() and pid.read_text():
                break
            time.sleep(0.1)
        root = clone.parent
    assert not root.exists() and not alive(pid)


def test_without_lsof_the_processes_come_from_proc(tmp_path, monkeypatch):
    clone, proc = tmp_path / "clone", tmp_path / "proc"
    (clone / "a").mkdir(parents=True)
    sleeper = subprocess.Popen(["sleep", "300"])
    for pid, cwd in ((sleeper.pid, clone / "a"), (1, tmp_path), (2, tmp_path / "gone")):
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cwd").symlink_to(cwd)
    (proc / "3").mkdir()
    (proc / "3" / "cwd").write_text("not a link")
    monkeypatch.setattr(sandbox, "LSOF", "no-such-lsof-here")
    monkeypatch.setattr(sandbox, "PROC", proc)
    monkeypatch.setattr(sandbox, "SETTLE", 0)  # the fake /proc keeps listing the killed sleeper: every pass settles
    sandbox.remove(clone)
    assert not clone.exists() and sleeper.wait(timeout=5) == -signal.SIGKILL


def test_held_back_files_keep_their_mode_and_non_ascii_names(case_repo):
    script = case_repo.path / "tests" / "run_test.sh"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    fix = dated_commit(case_repo.path, {"tests/test_é.py": BASE_TEST}, "Add checks (#13)")
    case = captured(case_repo, fix)
    assert case.tests == ["tests/run_test.sh", "tests/test_é.py"]
    with sandbox.clone_at(case_repo.path, case.start) as clone:
        sandbox.stage_tests(clone, case_repo.path, case)
        assert os.access(clone / "tests/run_test.sh", os.X_OK) and not os.access(clone / "tests/test_é.py", os.X_OK)
        sandbox.stage_tests(clone, case_repo.path, case, only=["tests/test_é.py"])
        assert not (clone / "tests/run_test.sh").exists()


def test_check_cli_without_an_attempt_reports_each_case(case_repo, tmp_path, clones):
    request = tmp_path / "r.md"
    request.write_text("Fix add.")
    for fix in (case_repo.merge, case_repo.breaks_gate):
        evalcases.main(
            ["--repo", str(case_repo.path), "capture", "--fix", fix, "--request-file", str(request)], io.StringIO()
        )
    out = io.StringIO()
    assert evalcases.main(["--repo", str(case_repo.path), "check", "--all", "--no-attempt"], out) == evalcases.OK
    assert f"{case_repo.merge[:12]}: healthy" in out.getvalue()
    assert f"{case_repo.breaks_gate[:12]}: unhealthy (Lint: test ! -e BROKEN)" in out.getvalue()
    assert load_case(store_dir(case_repo.path), case_repo.merge[:12]).state == "healthy"
    assert not list(clones.glob("compost-case-*/calc"))


def test_oli612_ac1_held_back_files_are_read_at_the_fix_once(case_repo):
    script = case_repo.path / "tests" / "run_test.sh"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    case = captured(case_repo, dated_commit(case_repo.path, {"tests/test_mul.py": BASE_TEST}, "Add checks (#14)"))
    with sandbox.clone_at(case_repo.path, case.start) as clone:
        sandbox.stage_tests(clone, case_repo.path, case)
        staged = {path: ((clone / path).read_bytes(), os.access(clone / path, os.X_OK)) for path in case.tests}
        for path in case.tests:
            (clone / path).unlink()
        (case_repo.path / ".git").rename(case_repo.path / ".git-away")
        try:
            sandbox.stage_tests(clone, case_repo.path, case)
            again = {path: ((clone / path).read_bytes(), os.access(clone / path, os.X_OK)) for path in case.tests}
            assert again == staged and sandbox.altered_tests(clone, case_repo.path, case) == []
        finally:
            (case_repo.path / ".git-away").rename(case_repo.path / ".git")
