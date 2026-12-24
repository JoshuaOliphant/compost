# ABOUTME: Tests testing.md's gate record: times and fast marks (AC-13), running every fast gate and listing failures
# ABOUTME: (AC-14, AC-16), the Limits line that turns the red stop on, and that a gate never sees the plugin's key.
import os
import subprocess
import sys

import fast_gates
import gate_record
import pytest
from conftest import PLUGIN_ROOT
from gate_record import Row

HEADER = "# Tests and gates\n\n## Gates\n\nRun in order.\n\n| Gate | Command | Status |\n|---|---|---|\n"
AFTER = "\nSetup: none\n\n## Coverage\n\n| Gate | Command |\n|---|---|\n| Not | `one` |\n"


def doc(*gates: tuple[str, str], status: str = "passing") -> str:
    return HEADER + "".join(f"| {name} | `{command}` | {status} |\n" for name, command in gates) + AFTER


@pytest.fixture
def repo(tmp_path):
    def write(text: str):
        path = tmp_path / gate_record.TESTING_DOC
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return tmp_path

    return write


def marks(rows: list[Row]) -> dict[str, str]:
    return {row.name: row.speed for row in rows}


@pytest.mark.parametrize(
    ("times", "expected"),
    [
        ([41, 0.4], ["fast", "fast"]),
        ([120], ["fast"]),
        ([120.1], ["slow"]),
        ([100, 30, 20], ["fast", "slow", "fast"]),
        ([281, 5], ["slow", "fast"]),
    ],
    ids=["all fit", "exactly the budget", "just over", "a later gate still fits", "a slow first gate takes nothing"],
)
def test_ac13_a_gate_is_fast_when_it_fits_in_what_the_gates_before_it_left(times, expected):
    recorded = [Row(f"g{index}", "x") for index in range(len(times))]
    marked = gate_record.mark(recorded, {f"g{index}": seconds for index, seconds in enumerate(times)})
    assert [row.speed for row in marked] == expected
    assert [row.seconds for row in marked] == times


def test_ac13_a_broken_or_untimed_gate_is_never_fast():
    marked = gate_record.mark([Row("Types", "ty", broken=True), Row("Lint", "ruff")], {"Types": 1.0})
    assert marks(marked) == {"Types": "", "Lint": ""} and not any(row.fast for row in marked)


@pytest.mark.parametrize(
    ("recorded", "timed", "expected"),
    [
        ([Row("Suite", "x", seconds=50, speed="slow")], {"Suite": 50}, {"Suite": "slow"}),
        ([Row("Suite", "x", seconds=200, speed="fast")], {"Suite": 210}, {"Suite": "fast"}),
        (
            [Row("Suite", "x", seconds=50, speed="slow"), Row("E2E", "y", seconds=110, speed="fast")],
            {"Suite": 5, "E2E": 110},
            {"Suite": "slow", "E2E": "fast"},
        ),
        ([Row("Suite", "x", seconds=130, speed="slow")], {"Suite": 60}, {"Suite": "fast"}),
        (
            [Row("Suite", "x", seconds=100, speed="fast"), Row("E2E", "y", seconds=30, speed="slow")],
            {"Suite": 10, "E2E": 30},
            {"Suite": "fast", "E2E": "fast"},
        ),
        (
            [Row("Suite", "x", seconds=100, speed="slow"), Row("E2E", "y", seconds=30, speed="slow")],
            {"Suite": 100, "E2E": 30},
            {"Suite": "slow", "E2E": "fast"},
        ),
        ([Row("Types", "x", speed="fast")], {"Types": 130}, {"Types": "fast"}),
        ([Row("Types", "x", speed="slow")], {}, {"Types": "slow"}),
        ([Row("Types", "x", broken=True, seconds=5, speed="fast")], {}, {"Types": ""}),
        ([Row("Types", "x", broken=True, seconds=5, speed="slow", by_hand=True)], {}, {"Types": "slow"}),
    ],
    ids=[
        "slow by hand",
        "fast by hand",
        "a hand-made slow mark leaves its budget to the next gate",
        "a mark its old time explains is not by hand",
        "a gate the budget ran out for is not by hand",
        "a change by hand frees its budget for the gate it had crowded out",
        "fast by hand before it was ever timed",
        "slow by hand before it was ever timed",
        "a gate that broke since it was marked is not by hand",
        "a hand-made mark outlives a break",
    ],
)
def test_ac13_a_mark_changed_by_hand_is_kept_on_a_rerun(recorded, timed, expected):
    assert marks(gate_record.mark(recorded, timed)) == expected


def test_ac13_a_hand_made_mark_outlives_every_rerun_whatever_its_time(repo):
    text = table([Row("Suite", "x", seconds=50, speed="slow")])
    for seconds in (130, 50):
        text = gate_record.write(text, gate_record.mark(gate_record.rows(text), {"Suite": seconds}))
        assert f"| {seconds} s | slow, by hand |" in text


def test_only_the_gates_table_gets_the_new_columns():
    text = doc(("Lint", "true")).replace(
        "\nSetup: none\n", "\nSetup: none\n\n| Env | Value |\n|---|---|\n| Lint | `x` |\n"
    )
    written = gate_record.write(text, [Row("Lint", "true", seconds=1, speed="fast")])
    assert (
        "| Env | Value |\n|---|---|\n| Lint | `x` |\n" in written
        and "| Lint | `true` | passing | 1 s | fast |" in written
    )


def test_ac13_timing_writes_each_gates_duration_and_mark_and_changes_nothing_else(repo, capsys):
    text = doc(("Suite", "true"), ("Pipe", "true \\|\\| exit 1"))
    where = repo(text)
    assert fast_gates.main(["time", "--repo", str(where)]) == 0
    written = (where / gate_record.TESTING_DOC).read_text()
    assert (
        "| Gate | Command | Status | Time | Speed |\n|---|---|---|---|---|\n| Suite | `true` | passing | 0 s | fast |"
        in written
    )
    assert [(row.name, row.command, row.speed) for row in gate_record.rows(written)] == [
        ("Suite", "true", "fast"),
        ("Pipe", "true || exit 1", "fast"),
    ]
    assert all(row.seconds is not None for row in gate_record.rows(written))
    assert written.split("| Gate")[0] == text.split("| Gate")[0] and written.endswith(AFTER)
    assert "Suite: 0 s, fast" in capsys.readouterr().out
    fast_gates.main(["time", "--repo", str(where)])
    assert (where / gate_record.TESTING_DOC).read_text().count("Speed") == 1


def test_a_gate_that_fails_while_timed_gets_no_time_and_is_listed(repo, capsys):
    where = repo(doc(("Suite", "echo two broke; exit 3"), ("Lint", "true")))
    assert fast_gates.main(["time", "--repo", str(where)]) == 1
    suite, lint = gate_record.rows((where / gate_record.TESTING_DOC).read_text())
    assert (suite.seconds, suite.speed, lint.speed) == (None, "", "fast")
    out = capsys.readouterr().out
    assert "Suite: not timed, no mark" in out and "two broke" in out
    assert out.endswith("Failed:\n- Suite: `echo two broke; exit 3`\n")


def fast(*gates: tuple[str, str], speed: str = "fast") -> list[Row]:
    return [Row(name, command, seconds=1, speed=speed) for name, command in gates]


def table(rows: list[Row]) -> str:
    return gate_record.write(doc(*((row.name, row.command) for row in rows)), rows)


def test_ac14_every_fast_gate_runs_and_the_output_ends_with_the_list_of_failures(repo, capsys):
    rows = fast(("Lint", "echo unused import; exit 1"), ("Format", "touch ran"), ("Types", "echo bad type; exit 2"))
    where = repo(table(rows + fast(("Suite", "touch slow-ran"), speed="slow")))
    assert fast_gates.main(["run", "--repo", str(where)]) == 1
    assert (where / "ran").exists() and not (where / "slow-ran").exists()
    out = capsys.readouterr().out
    assert "unused import" in out and "bad type" in out
    assert "Not run, because they are slow: Suite" in out and "Passed: Format" in out
    assert out.endswith("Failed:\n- Lint: `echo unused import; exit 1`\n- Types: `echo bad type; exit 2`\n")


def test_a_green_run_passes_and_a_record_with_nothing_to_run_exits_2(repo, tmp_path, capsys):
    assert fast_gates.main(["run", "--repo", str(repo(table(fast(("Lint", "true")))))]) == 0
    assert fast_gates.main(["run", "--repo", str(repo(table(fast(("Suite", "true"), speed="slow"))))]) == 2
    assert "No gate is marked fast" in capsys.readouterr().err
    assert fast_gates.main(["run", "--repo", str(tmp_path / "elsewhere")]) == 2
    assert "records no gate" in capsys.readouterr().err


def test_a_run_past_the_budget_stops_there_and_says_so(repo, capsys, monkeypatch):
    rows = fast(("Hangs", "sleep 30"), ("Lint", "touch ran"))
    monkeypatch.setattr(gate_record, "BUDGET", 0.3)
    where = repo(table(rows))
    assert fast_gates.main(["run", "--repo", str(where)]) == 1
    assert "took longer than 0.3 seconds" in capsys.readouterr().out and not (where / "ran").exists()


def test_a_gate_whose_turn_comes_after_the_budget_is_not_started(tmp_path):
    started, before_lint, before_late = 0, 1, 11
    ticks = iter([started, before_lint, before_late])
    result = gate_record.run_fast(fast(("Lint", "true"), ("Late", "touch ran")), tmp_path, 10, lambda: next(ticks))
    assert (result.ran, result.timed_out) == (["Lint"], True)
    assert not (tmp_path / "ran").exists()


def test_ac16_timing_says_when_no_gate_fits_the_budget(repo, capsys, monkeypatch):
    where = repo(doc(("Suite", "true")))
    monkeypatch.setattr(gate_record, "BUDGET", -1.0)
    fast_gates.main(["time", "--repo", str(where)])
    assert "the red stop has nothing to run in this repo" in capsys.readouterr().out


def test_a_gate_sees_neither_the_plugins_key_nor_uvs_interpreter(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY", "secret")
    monkeypatch.setenv("VIRTUAL_ENV", "/uv/env")
    monkeypatch.setenv("PATH", "/uv/env/bin:/usr/bin:/bin")
    leaks = 'echo "$CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY$VIRTUAL_ENV$PATH" > seen'
    gate_record.run_fast(fast(("Lint", leaks)), tmp_path)
    assert (tmp_path / "seen").read_text() == "/usr/bin:/bin\n"


def test_a_gate_finds_the_tools_of_the_virtualenv_its_repo_has_activated(repo):
    """`uv run` takes a repo's own .venv for the script's unless the script brings its header, and a gate would then lose
    that .venv from its PATH."""
    where = repo(doc(("Lint", "mytool")))
    venv = where / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    (venv / "bin" / "mytool").write_text("#!/bin/sh\n")
    (venv / "bin" / "mytool").chmod(0o755)
    env = {**os.environ, "VIRTUAL_ENV": str(venv), "PATH": f"{venv / 'bin'}{os.pathsep}{os.environ['PATH']}"}
    command = ["uv", "run", "--quiet", str(PLUGIN_ROOT / "scripts" / "fast_gates.py"), "time"]
    ran = subprocess.run(command, cwd=where, env=env, capture_output=True, text=True, check=False)
    assert (ran.returncode, ran.stdout.splitlines()[-1].endswith("fast")) == (0, True), ran.stdout + ran.stderr


@pytest.mark.parametrize(
    ("limits", "on"),
    [
        ("## Limits\n\nRed stop: on\n", True),
        ("## Limits\n\nRed stop: on.\nCI lock: declined\n", True),
        ("## Limits\n\nRed stop: off\n", False),
        ("## Limits\n\nRed stop: undecided\n", False),
        ("## Notes\n\nRed stop: on\n", False),
        ("## Limits\n\n```\nRed stop: on\n```\n", False),
        ("## Limits\n\nRed stop: on hold\n", False),
        ("", False),
    ],
)
def test_only_the_limits_section_saying_on_turns_the_red_stop_on(limits, on):
    assert gate_record.red_stop_on(f"# Tests\n\n{limits}\n## Run\n") is on
