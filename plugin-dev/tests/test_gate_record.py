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
    marked, ours = gate_record.mark(recorded, {f"g{index}": seconds for index, seconds in enumerate(times)}, {})
    assert [row.speed for row in marked] == expected == list(ours.values())
    assert [row.seconds for row in marked] == times


def test_ac13_a_broken_or_untimed_gate_is_never_fast():
    recorded = [Row("Types", "ty", broken=True), Row("Lint", "ruff", seconds=1, speed="fast")]
    marked, ours = gate_record.mark(recorded, {"Types": 1.0}, {"Lint": "fast"})
    assert marks(marked) == {"Types": "", "Lint": ""} and ours == {} and marked[1].seconds is None


SUITE_FAST = {"Suite": "fast"}


@pytest.mark.parametrize(
    ("speeds", "timed", "given", "expected"),
    [
        ({"Suite": "slow"}, {"Suite": 50}, SUITE_FAST, {"Suite": "slow"}),
        ({"Suite": "fast"}, {"Suite": 210}, {"Suite": "slow"}, {"Suite": "fast"}),
        ({"Suite": "fast"}, {"Suite": 210}, {}, {"Suite": "fast"}),
        ({"Suite": "fast"}, {}, {}, {"Suite": "fast"}),
        ({"Suite": "fast"}, {"Suite": 210}, SUITE_FAST, {"Suite": "slow"}),
        ({"Suite": ""}, {"Suite": 5}, {}, {"Suite": "fast"}),
        (
            {"Suite": "slow", "E2E": "slow"},
            {"Suite": 100, "E2E": 30},
            {"Suite": "fast", "E2E": "slow"},
            {"Suite": "slow", "E2E": "fast"},
        ),
        ({"E2E": "slow"}, {"E2E": 50}, {"Suite": "fast", "E2E": "slow"}, {"E2E": "fast"}),
        ({"Suite": "fast", "E2E": ""}, {"Suite": 100, "E2E": 30}, {}, {"Suite": "fast", "E2E": "slow"}),
    ],
    ids=[
        "made slow by hand",
        "made fast by hand",
        "marked before it was ever timed",
        "marked by hand and failing now",
        "the program's own mark follows the time",
        "an emptied cell is the program's again",
        "a gate made slow by hand leaves its budget to the next",
        "a gate that left the table leaves its budget to the next",
        "a hand-made fast mark still takes its time from the budget",
    ],
)
def test_ac13_a_mark_changed_by_hand_is_kept_on_a_rerun(speeds, timed, given, expected):
    recorded = [Row(name, "x", seconds=1, speed=speed) for name, speed in speeds.items()]
    assert marks(gate_record.mark(recorded, timed, given)[0]) == expected


def test_ac13_a_hand_made_mark_outlives_every_rerun_and_the_comment_that_shows_it(repo):
    where = repo(doc(("Suite", "true"), ("Lint", "true")))
    path = where / gate_record.TESTING_DOC
    fast_gates.main(["time", "--repo", str(where)])
    assert '| fast |\n<!-- fast_gates.py marked {"Suite": "fast", "Lint": "fast"} -->\n\nSetup' in path.read_text()
    path.write_text(path.read_text().replace("s | fast |", "s | slow |", 1))
    for _ in range(2):
        fast_gates.main(["time", "--repo", str(where)])
        assert marks(gate_record.rows(path.read_text())) == {"Suite": "slow", "Lint": "fast"}
        assert (
            path.read_text().count("<!--") == 1 and '<!-- fast_gates.py marked {"Lint": "fast"} -->' in path.read_text()
        )


def test_a_comment_that_no_longer_parses_leaves_every_mark_to_the_user():
    assert gate_record.program_marks("## Gates\n\n<!-- fast_gates.py marked oops -->\n") == {}


def test_a_table_that_ends_the_file_still_gets_the_comment():
    text = HEADER + "| Lint | `true` | passing |\n"
    written = gate_record.write(text, [Row("Lint", "true", seconds=1, speed="fast")], {"Lint": "fast"})
    assert written.endswith('| 1 s | fast |\n<!-- fast_gates.py marked {"Lint": "fast"} -->\n')


def test_a_second_table_in_the_section_is_neither_run_nor_changed(repo):
    second = "\nSetup: none\n\n| Env | Value |\n|---|---|\n| Reset | `touch ran` |\n"
    where = repo(doc(("Lint", "true")).replace("\nSetup: none\n", second))
    assert fast_gates.main(["time", "--repo", str(where)]) == 0
    assert second in (where / gate_record.TESTING_DOC).read_text() and not (where / "ran").exists()


EXAMPLE = "| Gate | Command |\n|---|---|\n| Lint | `touch ran` |\n"


@pytest.mark.parametrize(
    "fenced",
    [
        f"```\n{EXAMPLE}```\n",
        f"~~~ a `quoted` word\n{EXAMPLE}~~~\n",
        f"~~~\n```\n{EXAMPLE}~~~\n",
        f"````\n```\n{EXAMPLE}````\n",
        f"```\n``` still inside\n{EXAMPLE}```\n",
        f"```\n{EXAMPLE}`````  \n",
    ],
    ids=[
        "backticks",
        "tildes whose info string has a backtick",
        "another kind of fence inside",
        "a shorter fence inside",
        "a fence with an info string inside",
        "closed by a longer fence",
    ],
)
def test_a_table_in_a_fence_is_neither_read_nor_written(fenced):
    text = doc(("Lint", "true")).replace("Run in order.\n", fenced)
    assert [row.command for row in gate_record.rows(text)] == ["true"]
    written = gate_record.write(text, [Row("Lint", "true", seconds=1, speed="fast")], {"Lint": "fast"})
    assert fenced in written and written.count("| fast |") == 1


def test_inline_code_of_three_backticks_opens_no_fence():
    assert len(gate_record.rows(doc(("Lint", "true")).replace("Run in order.", "```x``` runs in order."))) == 1


def test_only_the_gates_section_and_its_own_comment_are_written():
    before = "## Notes\n\n<!-- fast_gates.py marked {} -->\n| Gate | Command |\n|---|---|\n| Lint | `one` |\n\n"
    text = before + doc(("Lint", "true"))
    written = gate_record.write(text, [Row("Lint", "true", seconds=1, speed="fast")], {"Lint": "fast"})
    assert written.startswith(before + "# Tests") and written.endswith(AFTER) and written.count("| 1 s | fast |") == 1


def test_an_indented_table_with_a_capitalized_mark_and_a_pipe_in_a_name_is_read_and_written():
    text = "## Gates\n\n  | Gate | Command | Status | Speed |\n  |---|---|---|---|\n  | A\\|B | `true` | passing | Fast |\n"
    [row] = gate_record.rows(text)
    assert (row.name, row.speed) == ("A|B", "fast")
    assert "| A\\|B | `true` | passing | slow | 9 s |\n" in gate_record.write(
        text, [Row("A|B", "true", False, 9, "slow")], {}
    )


def test_two_gates_of_one_name_are_refused_before_anything_runs(repo, capsys):
    where = repo(doc(("Tests", "touch ran"), ("Tests", "true")))
    assert fast_gates.main(["time", "--repo", str(where)]) == 2
    assert "more than one gate named Tests" in capsys.readouterr().err and not (where / "ran").exists()


@pytest.mark.parametrize(("cell", "seconds"), [("41 s", 41), ("0.4s", 0.4), ("2 min", None), ("...", None), ("", None)])
def test_only_a_time_in_seconds_is_read(cell, seconds):
    table = f"## Gates\n\n| Gate | Command | Time |\n|---|---|---|\n| Lint | `true` | {cell} |\n"
    assert [row.seconds for row in gate_record.rows(table)] == [seconds]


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
    return gate_record.write(doc(*((row.name, row.command) for row in rows)), rows, marks(rows))


def test_ac14_every_fast_gate_runs_and_the_output_ends_with_the_list_of_failures(repo, capsys):
    rows = fast(("Lint", "echo unused import; exit 1"), ("Format", "touch ran"), ("Types", "echo bad type; exit 2"))
    where = repo(table(rows + fast(("Suite", "touch slow-ran"), speed="slow")))
    assert fast_gates.main(["run", "--repo", str(where)]) == 1
    assert (where / "ran").exists() and not (where / "slow-ran").exists()
    out = capsys.readouterr().out
    assert "\nLint failed:\nunused import\n\nTypes failed:\nbad type\n\nFailed:\n" in out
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


def test_a_last_gate_cut_off_by_the_budget_is_out_of_time_and_not_failed(tmp_path):
    result = gate_record.run_fast(fast(("Lint", "true"), ("Hangs", "sleep 30")), tmp_path, 0.3)
    assert (result.ran, result.failed, result.timed_out) == (["Lint"], [], True)


def test_a_broken_gate_marked_fast_by_hand_is_not_run(repo, capsys):
    text = table(fast(("Lint", "true"), ("Types", "touch ran"))).replace(
        "`touch ran` | passing", "`touch ran` | Broken"
    )
    where = repo(text)
    assert fast_gates.main(["run", "--repo", str(where)]) == 0
    assert "Not run, because they are slow: Types" in capsys.readouterr().out and not (where / "ran").exists()


def test_a_run_with_no_gate_that_passed_says_none(repo, capsys):
    fast_gates.main(["run", "--repo", str(repo(table(fast(("Lint", "false")))))])
    assert "Passed: none\n" in capsys.readouterr().out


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
    monkeypatch.setenv("COVERAGE_PROCESS_START", "/dev/coveragerc")
    monkeypatch.setenv("VIRTUAL_ENV", "/uv/env")
    monkeypatch.setenv("PATH", "/uv/env/bin:/usr/bin:/bin")
    leaks = 'echo "$CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY$COVERAGE_PROCESS_START$VIRTUAL_ENV$PATH" > seen'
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


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("# T\n", "# T\n\n## Limits\n\nCI lock: written\n"),
        ("# T\n\n## Limits\n", "# T\n\n## Limits\n\nCI lock: written\n"),
        ("## Limits", "## Limits\n\nCI lock: written\n"),
        ("## Limits\n\nRed stop: on\n\n## Run\n", "## Limits\n\nRed stop: on\nCI lock: written\n\n## Run\n"),
        ("## Limits\n\nRed stop: on", "## Limits\n\nRed stop: on\nCI lock: written\n"),
        ("## Limits\n\nCI lock:\nRed stop: on\n", "## Limits\n\nCI lock: written\nRed stop: on\n"),
        ("## Limits\n\nCI lock:\nCI lock: declined\nNote.\n", "## Limits\n\nCI lock: written\nNote.\n"),
        (
            "CI lock: mine\n\n```\n## Limits\nCI lock: x\n```\n\n## Limits\n\nCI lock: declined\n",
            "CI lock: mine\n\n```\n## Limits\nCI lock: x\n```\n\n## Limits\n\nCI lock: written\n",
        ),
    ],
    ids=[
        "no section",
        "an empty section",
        "a heading that ends the file",
        "a section before another",
        "a section that ends the file",
        "a blank line for it",
        "two lines for it",
        "examples elsewhere",
    ],
)
def test_an_answer_takes_the_place_of_every_line_the_limit_had(before, after):
    written = gate_record.set_limit(before, "CI lock", "written")
    assert written == after and gate_record.limit(written, "CI lock") == "written"
    assert gate_record.set_limit(written, "CI lock", "written") == written
