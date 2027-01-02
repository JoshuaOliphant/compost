# ABOUTME: Tests the red stop through the Stop hook's entry point, on real git repos with real gate commands: when a run
# ABOUTME: is sent back, how often, which stops it leaves alone, what it logs, and that it fails open (OLI-650).
import io
import json
from pathlib import Path

import gate_record
import pytest
import red_stop
import stop_hook
from conftest import PLUGIN_ROOT, commit, run_git
from test_stop_guard import (
    ASKED,
    HEADLESS,
    LOADS_FINISH,
    LOADS_IMPLEMENT,
    LOADS_PAUSE,
    LOADS_SIFT,
    NOTIFIED,
    READS_ISSUES,
    queued,
    SHORT_PATH,
    SLASH_IMPLEMENT,
    judging,
    refuse,
    said,
    user,
)

LOADED_NOW = {**LOADS_IMPLEMENT, "timestamp": "2026-12-24T02:00:00.123Z"}
DONE = said("m1", "All issues landed and the pull request is up.")
WAITS = said("m2", "Which library do you prefer?")
EARLIER, LOADED, LATER = "2026-12-24T01:00:00Z", "2026-12-24T02:00:00.123Z", "2026-12-24T03:00:00+00:00"
SESSION = "11111111-2222-3333-4444-555555555555"
ON = "## Limits\n\nRed stop: on\n"
# Each gate fails while its file is in the checkout, and leaves a line in $RAN when it runs.
LINT = ("Lint", 'echo Lint >> "$RAN"; test ! -e LINT || { echo unused import; exit 1; }', "fast")
TYPES = ("Types", 'echo Types >> "$RAN"; test ! -e TYPES || { echo bad type; exit 1; }', "fast")
SUITE = ("Suite", 'echo Suite >> "$RAN"', "slow")


def record(*gates: tuple[str, str, str], limits: str = ON) -> str:
    rows = "".join(
        f"| {name} | `{command.replace('|', chr(92) + '|')}` | passing | 1 s | {speed} |\n"
        for name, command, speed in gates
    )
    return f"# Tests\n\n## Gates\n\n| Gate | Command | Status | Time | Speed |\n|---|---|---|---|---|\n{rows}\n{limits}"


class Run:
    """An implement run in a repo whose main records the gates, on a feature branch with one change committed."""

    def __init__(self, repo: Path, home: Path, doc: str):
        self.repo, self.home, self.entries = repo, home, [LOADED_NOW, DONE]
        self.log = home / "stop-guard.log"
        commit(repo, {gate_record.TESTING_DOC: doc}, "record the gates")
        run_git(repo, "switch", "-q", "-c", "feature")
        commit(repo, {"file.txt": "changed\n"}, "a change")

    def write(self, name: str, text: str = "x\n") -> None:
        (self.repo / name).write_text(text)

    def stop(self, *entries: dict, client=None, continuing: bool = False, **hook) -> dict | None:
        path = self.home / "session.jsonl"
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries or self.entries))
        given = {
            "session_id": SESSION,
            "transcript_path": str(path),
            "cwd": str(self.repo),
            "stop_hook_active": continuing,
            "background_tasks": [],
        }
        return stop_hook.decide({**given, **hook}, client or judging(0.0, 0.0))

    @property
    def ran(self) -> list[str]:
        file = self.home / "ran"
        return file.read_text().split() if file.exists() else []

    @property
    def verdicts(self) -> list[str]:
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [line.split("red stop: ", 1)[1].split(";")[0] for line in lines if "red stop: " in line]


@pytest.fixture
def start(work_repo, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(stop_hook, "LOG", home / "stop-guard.log")
    monkeypatch.setattr(red_stop, "STATES", home / "red-stop")
    monkeypatch.setenv("RAN", str(home / "ran"))
    for name in (red_stop.SWITCH, "CLAUDE_PROJECT_DIR", "COMPOST_SESSION"):
        monkeypatch.delenv(name, raising=False)

    def make(*gates, limits: str = ON) -> Run:
        return Run(work_repo, home, record(*(gates or (LINT, SUITE, TYPES)), limits=limits))

    return make


def test_ac1_a_red_stop_names_what_failed_with_its_output_and_the_gates_it_left_out(start):
    run = start()
    run.write("LINT")
    answer = run.stop()
    assert answer["decision"] == "block"
    assert "unused import" in answer["reason"] and "Failed:\n- Lint: `" in answer["reason"]
    assert "Types failed" not in answer["reason"]
    assert "Not run here, because they are slow: Suite." in answer["reason"]
    assert run.ran == ["Lint", "Types"]


def test_ac2_a_green_stop_goes_through_with_no_message(start):
    run = start()
    assert run.stop() is None
    assert (run.ran, run.verdicts) == (["Lint", "Types"], ["passed"])


@pytest.mark.parametrize(
    ("change", "checked_again"),
    [
        (lambda run: None, False),
        (lambda run: commit(run.repo, {}, "commit what was checked"), False),
        (lambda run: run.write("file.txt", "again\n"), True),
        (lambda run: run.write("new.txt"), True),
    ],
    ids=["nothing changed", "the checked files were committed", "a tracked file changed", "an untracked file added"],
)
def test_ac3_a_tree_unchanged_since_its_last_green_check_is_not_checked_again(start, change, checked_again):
    run = start(LINT)
    run.write("draft.txt")
    run.stop()
    change(run)
    assert run.stop() is None
    assert run.verdicts == ["passed", "passed" if checked_again else "skipped as unchanged"]
    assert len(run.ran) == 1 + checked_again


def test_a_file_a_gate_writes_does_not_read_as_a_change(start):
    run = start(("Report", 'echo Report >> "$RAN"; date +%N > report.txt', "fast"))
    run.stop()
    run.stop()
    assert run.verdicts == ["passed", "skipped as unchanged"]


def test_ac4_the_third_send_back_is_the_last_and_the_run_is_left_alone_until_a_check_passes(start):
    run = start()
    run.write("LINT")
    first, second, third = run.stop(), run.stop(continuing=True), run.stop(continuing=True)
    assert [bool(answer) for answer in (first, second, third)] == [True] * 3
    assert "last send-back" not in second["reason"] and "send-back 2 of 3" in second["reason"]
    assert "This is the last send-back" in third["reason"] and "record there that the run gave up" in third["reason"]
    fourth = run.stop(continuing=True)
    assert "decision" not in fourth and "Lint" in fourth["systemMessage"]
    checks = len(run.ran)
    assert run.stop() is None and len(run.ran) == checks, "an unchanged red tree is not checked again after a give-up"
    run.write("other.txt")
    assert run.stop() is None and len(run.ran) > checks
    assert run.verdicts == ["sent back"] * 3 + ["gave up"] + ["still red after a give-up"] * 2
    (run.repo / "LINT").unlink()
    assert run.stop() is None
    run.write("LINT")
    assert "send-back 1 of 3 in a row" in run.stop()["reason"]
    assert run.verdicts[-2:] == ["passed", "sent back"]


def test_a_green_fourth_stop_goes_through_without_a_notice(start):
    run = start()
    run.write("LINT")
    for _ in range(3):
        run.stop()
    (run.repo / "LINT").unlink()
    assert run.stop() is None and run.verdicts[-1] == "passed"


def test_ac5_loading_finish_does_not_end_the_red_stops_run(start):
    run = start()
    run.write("LINT")
    assert run.stop(LOADS_IMPLEMENT, LOADS_FINISH, DONE)["decision"] == "block"


def test_a_sift_run_is_held_too(start):
    run = start()
    run.write("LINT")
    assert run.stop(user("/loop sift the backlog"), LOADS_SIFT, DONE)["decision"] == "block"


WORKING = {"id": "t1", "status": "running"}


@pytest.mark.parametrize(
    ("entries", "hook"),
    [
        ([LOADS_IMPLEMENT, user("How far along are you?"), DONE], {}),
        ([LOADS_IMPLEMENT, queued("How far along are you?"), DONE], {}),
        ([LOADS_IMPLEMENT, queued("Stop here."), LOADS_PAUSE, NOTIFIED, DONE], {}),
        *(
            ([LOADS_IMPLEMENT, DONE], {"background_tasks": [{**WORKING, "type": kind}]})
            for kind in ("subagent", "teammate", "workflow", "cloud session")
        ),
        ([said("m0", "compost:implement is one of my skills."), DONE], {}),
        ([said("m0", "Type <command-name>/compost:implement</command-name> to start."), DONE], {}),
        ([{**LOADS_IMPLEMENT, "isSidechain": True}, DONE], {}),
        ([LOADS_IMPLEMENT, user("Stop here."), LOADS_PAUSE, NOTIFIED, DONE], {}),
        ([ASKED, LOADS_IMPLEMENT, SHORT_PATH, DONE], {}),
        ([ASKED, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, DONE], {}),
        ([LOADS_IMPLEMENT, DONE], {"cwd": "/"}),
        ([LOADS_IMPLEMENT, DONE], {"cwd": None}),
    ],
    ids=[
        "answers a message the user typed",
        "answers a message typed while it worked",
        "paused after a message typed while it worked",
        "a subagent is still running",
        "a teammate is still running",
        "a workflow is still running",
        "a cloud session is still running",
        "neither implement nor sift loaded",
        "only wrote the command",
        "loaded in a subagent's own transcript",
        "paused after the user sent a message",
        "a short path whose user is there",
        "a short path whose user is there, after a notification",
        "outside a git repository",
        "no working directory",
    ],
)
def test_ac6_stops_the_red_stop_leaves_alone(start, entries, hook):
    run = start()
    run.write("LINT")
    assert run.stop(*entries, **hook) is None
    assert (run.ran, run.verdicts) == ([], [])


@pytest.mark.parametrize(
    "limits",
    ["## Limits\n\nRed stop: off\n", "", "## Limits\n\nRed stop: undecided\n"],
    ids=["off", "unset", "undecided"],
)
def test_ac6_a_repo_that_did_not_turn_it_on_is_left_alone(start, limits):
    run = start(limits=limits)
    run.write("LINT")
    assert run.stop() is None and run.ran == []


def test_ac6_a_branch_with_no_change_from_its_base_is_left_alone(start):
    run = start(("Lint", 'echo Lint >> "$RAN"; exit 1', "fast"))
    commit(run.repo, {"file.txt": run_git(run.repo, "show", "main:file.txt") + "\n"}, "undo the change")
    assert run.stop() is None and run.ran == []


@pytest.mark.parametrize(
    "entry",
    [
        queued("Lane 1 finished.", commandMode="task-notification"),
        user("<task-notification>Lane 1 finished.</task-notification>\n"),
        user([{"type": "tool_result", "content": "ok"}], origin={"kind": "human"}),
    ],
    ids=["a queued notification", "a notification and a line break", "a tool's result"],
)
def test_what_arrives_while_it_works_and_nobody_typed_is_no_message(start, entry):
    run = start()
    run.write("LINT")
    assert run.stop(LOADS_IMPLEMENT, entry, DONE)["decision"] == "block"


@pytest.mark.parametrize(
    "entries",
    [
        [ASKED, LOADED_NOW, DONE],
        [NOTIFIED, LOADED_NOW, SHORT_PATH, DONE],
        [ASKED, LOADED_NOW, SHORT_PATH, LOADS_IMPLEMENT, DONE],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("Now sift the backlog."), LOADS_SIFT, DONE],
        [user("sift the backlog"), LOADS_SIFT, LOADED_NOW, SHORT_PATH, NOTIFIED, DONE],
        [ASKED, LOADED_NOW, SHORT_PATH, READS_ISSUES, NOTIFIED, DONE],
    ],
    ids=[
        "no line",
        "nobody typed the request",
        "implement loaded again since the line",
        "a sift run after it",
        "the line in a sift run",
        "the line in a run on a parent's issues",
    ],
)
def test_ac26_a_short_path_with_nobody_there_is_held_like_any_run(start, entries):
    run = start()
    run.write("LINT")
    assert run.stop(*entries)["decision"] == "block"


def test_a_run_already_sent_back_cannot_print_its_way_out(start):
    run = start()
    run.write("LINT")
    assert run.stop(ASKED, LOADED_NOW, DONE)["decision"] == "block"
    assert run.stop(ASKED, LOADED_NOW, DONE, SHORT_PATH, DONE, continuing=True)["decision"] == "block"


def test_ac26_a_script_that_goes_on_after_a_send_back_opens_no_way_out(start):
    run = start()
    run.write("LINT")
    assert run.stop(ASKED, LOADED_NOW, DONE)["decision"] == "block"
    script = user("go on", **HEADLESS)
    assert run.stop(ASKED, LOADED_NOW, DONE, script, LOADED_NOW, SHORT_PATH, DONE)["decision"] == "block"


def test_ac26_a_send_back_holds_only_the_run_it_was_for(start):
    run = start()
    run.write("LINT")
    assert run.stop(ASKED, LOADED_NOW, DONE)["decision"] == "block"
    assert (
        run.stop(ASKED, LOADED_NOW, DONE, user("Now build issue 13."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, DONE)
        is None
    )


def test_ac26_a_run_that_was_never_sent_back_may_still_turn_attended(start):
    run = start()
    assert run.stop(ASKED, LOADED_NOW, DONE) is None
    assert run.verdicts == ["passed"]
    run.write("LINT")
    assert run.stop(ASKED, LOADED_NOW, DONE, user("I'm back."), SHORT_PATH, NOTIFIED, DONE) is None


def test_a_dev_server_left_in_the_background_is_not_a_worker(start):
    run = start()
    run.write("LINT")
    assert run.stop(background_tasks=[{**WORKING, "type": "shell", "command": "npm run dev"}])["decision"] == "block"


def test_a_pause_the_agent_starts_on_its_own_does_not_end_the_run(start):
    run = start()
    run.write("LINT")
    assert run.stop(LOADS_IMPLEMENT, LOADS_PAUSE, DONE)["decision"] == "block"


def test_ac4_a_give_up_goes_through_even_when_its_message_waits_on_the_user(start):
    run = start()
    run.write("LINT")
    for _ in range(3):
        assert run.stop()["decision"] == "block"
    answer = run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1))
    assert "decision" not in answer and "still failing: Lint" in answer["systemMessage"]


def test_a_place_an_earlier_run_of_the_session_recorded_counts_for_nothing(start, tmp_path):
    run = start()
    run.write("LINT")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run_git(elsewhere, "init", "-q", "-b", "main")
    run_git(elsewhere, "config", "user.email", "t@example.com")
    run_git(elsewhere, "config", "user.name", "Tester")
    commit(elsewhere, {"file.txt": "x\n"}, "a repo that never opted in")
    place = {"tree": str(run.repo), "base": "main", "run": None}
    for at, held in ((EARLIER, False), (LATER, True)):
        red_stop.write_json(red_stop.session_file(SESSION, "place"), {**place, "at": at})
        assert bool(run.stop(cwd=str(elsewhere))) == held


def test_a_checkout_git_cannot_add_whole_is_checked_every_time(start):
    run = start()
    run_git(run.repo, "init", "-q", "sub")  # an untracked repository with no commit, which `git add` refuses
    assert run.stop() is None and run.stop() is None
    assert run.verdicts == ["passed", "passed"]
    run.write("LINT")
    assert run.stop()["decision"] == "block"


def test_ac7_a_send_back_leaves_the_stop_guard_its_one_nudge(start):
    run = start()
    run.write("LINT")
    assert "red stop" in run.stop()["reason"]
    (run.repo / "LINT").unlink()
    nudged = run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1), continuing=True)
    assert "compost stop-guard" in nudged["reason"] and "red stop" not in nudged["reason"]
    assert run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1), continuing=True) is None


def test_ac8_one_stop_can_be_refused_for_both_reasons_and_uses_up_the_nudge(start):
    run = start()
    run.write("LINT")
    answer = run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1))
    assert answer["reason"].startswith("compost red stop") and "compost stop-guard" in answer["reason"]
    again = run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1), continuing=True)
    assert "compost stop-guard" not in again["reason"]
    (run.repo / "LINT").unlink()
    assert run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1), continuing=True) is None


def test_a_stop_guard_that_cannot_answer_does_not_drop_the_send_back(start):
    run = start()
    run.write("LINT")
    assert run.stop(LOADS_IMPLEMENT, WAITS, client=refuse)["decision"] == "block"
    assert "allowed the stop after Unavailable" in run.log.read_text()


def test_ac9_running_out_of_time_lets_the_run_stop(start, monkeypatch):
    run = start(LINT)
    run.write("LINT")
    monkeypatch.setattr(gate_record, "BUDGET", 0)
    assert run.stop() is None and run.verdicts == ["timed out"]


def test_ac9_a_record_with_no_fast_gate_lets_the_run_stop(start):
    run = start(SUITE)
    assert run.stop() is None and run.verdicts == ["no fast gate"]


def test_ac9_an_error_of_its_own_lets_the_run_stop_and_names_the_error(start):
    run = start()
    red_stop.write_json(
        red_stop.session_file(SESSION, "place"),
        {"tree": str(run.repo), "base": "origin/never-existed", "run": None, "at": LATER},
    )
    assert run.stop() is None and run.verdicts == ["error"]
    assert "RedStopError: git merge-base failed" in run.log.read_text()


def test_ac9_a_count_it_cannot_save_lets_the_run_stop_and_names_the_error(start):
    run = start()
    run.write("LINT")
    red_stop.STATES.write_text("a file where the folder should be")
    assert run.stop() is None and run.verdicts == ["error"]
    assert "FileExistsError" in run.log.read_text()


def test_a_stop_it_leaves_alone_says_nothing_when_the_count_cannot_be_saved(start):
    run = start(limits="")
    red_stop.STATES.write_text("a file where the folder should be")
    assert run.stop(LOADS_IMPLEMENT, WAITS, client=judging(0.9, 0.1))["decision"] == "block"


def test_an_error_outside_a_repo_still_leaves_its_line(start, monkeypatch, tmp_path):
    run = start()
    monkeypatch.setattr(red_stop, "workplace", lambda session, cwd, since: 1 / 0)
    assert run.stop(cwd=str(tmp_path)) is None
    assert f"; run none; repo {tmp_path}; ZeroDivisionError" in run.log.read_text()


def test_an_error_before_the_checkout_is_known_names_where_the_session_was(start, monkeypatch):
    run = start()
    monkeypatch.setattr(red_stop, "workplace", lambda session, cwd, since: 1 / 0)
    assert run.stop() is None
    assert f"repo {run.repo}; ZeroDivisionError" in run.log.read_text()


def test_ac10_a_failure_that_mentions_a_missing_file_is_still_a_failure(start, capsys):
    run = start(("Suite", 'echo "cat: data.csv: No such file or directory"; exit 1', "fast"))
    path = run.home / "session.jsonl"
    path.write_text("".join(json.dumps(entry) + "\n" for entry in run.entries))
    hook = {"session_id": SESSION, "transcript_path": str(path), "cwd": str(run.repo)}
    assert stop_hook.main(io.StringIO(json.dumps(hook)), judging(0.0, 0.0)) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["decision"] == "block" and "No such file or directory" in answer["reason"]


def test_ac11_the_check_runs_in_the_worktree_the_run_recorded(start, monkeypatch):
    run = start()
    tree = run.home / "tree"
    run_git(run.repo, "switch", "-q", "main")
    run_git(run.repo, "worktree", "add", "-q", str(tree), "feature")
    (tree / "LINT").write_text("x\n")
    assert run.stop() is None, "the session's own checkout has no change to check"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)
    monkeypatch.chdir(tree)
    assert stop_hook.main(argv=["start", "--base", "main"]) == 0
    assert run.stop()["decision"] == "block"
    run_git(run.repo, "worktree", "remove", "--force", str(tree))
    assert run.stop() is None, "a worktree that is gone falls back to the session's checkout"


@pytest.mark.parametrize(
    "edited",
    [
        record(LINT, SUITE, TYPES, limits="## Limits\n\nRed stop: off\n"),
        record(TYPES),
        record((LINT[0], "true", "fast")),
        record((*LINT[:2], "slow"), TYPES),
    ],
    ids=["turned off", "gate dropped", "gate replaced", "gate marked slow"],
)
def test_ac12_a_branchs_own_edits_to_the_record_change_nothing(start, edited):
    run = start()
    commit(run.repo, {gate_record.TESTING_DOC: edited, "LINT": "x\n"}, "weaken the record")
    assert "Failed:\n- Lint" in run.stop()["reason"]


def test_ac32_each_verdict_leaves_one_line_with_who_where_and_what_failed(start):
    run = start()
    run.write("LINT")
    run.write("TYPES")
    run.stop()
    [line] = run.log.read_text().splitlines()
    when, rest = line.split(" ", 1)
    assert when.endswith("+00:00")
    assert rest == f"red stop: sent back; session {SESSION}; run none; repo {run.repo}; failed: Lint, Types"
    (run.repo / ".git" / "compost-session").write_text("s-abc123\n")
    run.stop()
    assert "; run s-abc123; " in run.log.read_text().splitlines()[-1]


def test_ac32_a_second_session_in_the_clone_is_logged_under_its_own_tag(start, monkeypatch):
    run = start()
    (run.repo / ".git" / "compost-session").write_text("s-first\n")
    monkeypatch.setenv("COMPOST_SESSION", "s-second")
    red_stop.start("main", run.repo, {"CLAUDE_CODE_SESSION_ID": SESSION})
    monkeypatch.delenv("COMPOST_SESSION")  # set for that one call, so the hook never sees it
    run.stop()
    assert "; run s-second; " in run.log.read_text()


def test_ac33_each_send_back_asks_for_the_one_record_with_the_runs_total(start):
    run = start()
    run.write("LINT")
    assert "sent back 1 in total, failing now Lint" in run.stop()["reason"]
    (run.repo / "LINT").unlink()
    run.stop()
    run.write("TYPES")
    reason = run.stop()["reason"]
    assert "one comment for the whole run" in reason and "sent back 2 in total, failing now Types" in reason
    assert "send-back 1 of 3 in a row" in reason


@pytest.mark.parametrize(
    ("entries", "total"),
    [
        ([LOADS_IMPLEMENT, DONE, LOADS_FINISH, LOADS_IMPLEMENT, DONE], 2),
        ([LOADS_IMPLEMENT, DONE, user("Now do the next one."), LOADS_IMPLEMENT, DONE], 1),
        ([LOADS_IMPLEMENT, DONE, SLASH_IMPLEMENT, DONE], 1),
    ],
    ids=["reloaded by the agent", "loaded after a message", "typed again"],
)
def test_only_the_user_starts_a_new_run_with_its_own_count(start, entries, total):
    run = start()
    run.write("LINT")
    run.stop()
    assert f"sent back {total} in total" in run.stop(*entries)["reason"]


@pytest.fixture
def switched(start, tmp_path, monkeypatch):
    run = start(limits="")
    file = tmp_path / "eval-record.md"
    file.write_text(record(LINT, limits=""))
    monkeypatch.setenv(red_stop.SWITCH, str(file))
    return run


def test_the_eval_switch_turns_it_on_with_the_record_it_names(switched):
    switched.write("LINT")
    assert switched.stop()["decision"] == "block" and switched.ran == ["Lint"]


def test_under_the_eval_switch_only_a_change_after_a_green_check_is_checked_again(switched):
    switched.stop()
    switched.stop()
    assert switched.ran == ["Lint"]
    switched.write("LINT")
    assert switched.stop()["decision"] == "block"


@pytest.mark.parametrize("where", ["checkout", "project"])
def test_a_switch_the_projects_own_settings_name_counts_for_nothing(switched, tmp_path, monkeypatch, where):
    project = switched.repo if where == "checkout" else tmp_path / "project"
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "settings.json").write_text(json.dumps({"env": {red_stop.SWITCH: "/elsewhere.md"}}))
    switched.write("LINT")
    assert switched.stop() is None and switched.ran == []


def test_a_switch_spelled_with_an_escape_in_the_projects_settings_counts_for_nothing(switched):
    (switched.repo / ".claude").mkdir()
    name = red_stop.SWITCH.replace("E", "\\u0045")
    (switched.repo / ".claude" / "settings.local.json").write_text(f'{{"env": {{"{name}": "/elsewhere.md"}}}}')
    switched.write("LINT")
    assert switched.stop() is None and switched.ran == []


@pytest.mark.parametrize("settings", ["not json", "{}"])
def test_the_switch_reads_settings_that_do_not_name_it_and_distrusts_ones_it_cannot_read(switched, settings):
    (switched.repo / ".claude").mkdir()
    (switched.repo / ".claude" / "settings.json").write_text(settings)
    switched.write("LINT")
    assert bool(switched.stop()) == (settings == "{}")
    assert switched.verdicts == (["sent back"] if settings == "{}" else [])


def test_the_eval_switch_works_in_a_trials_clone_which_has_no_branch_and_no_remote(switched, tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    run_git(trial, "init", "-q")
    run_git(trial, "fetch", "-q", str(switched.repo), "HEAD")
    run_git(trial, "checkout", "-q", "--detach", "FETCH_HEAD")
    (trial / "LINT").write_text("x\n")
    assert switched.stop(cwd=str(trial))["decision"] == "block"


def test_a_repo_with_no_default_branch_to_be_found_is_left_alone(start):
    run = start()
    run.write("LINT")
    run_git(run.repo, "branch", "-q", "-m", "main", "trunk")
    assert run.stop() is None and run.verdicts == []


def test_the_base_is_origins_default_branch_when_the_run_recorded_none(start, tmp_path):
    run = start()
    clone = tmp_path / "clone"
    run_git(run.repo, "switch", "-q", "main")
    run_git(tmp_path, "clone", "-q", str(run.repo), str(clone))
    run_git(clone, "config", "user.email", "t@example.com")
    run_git(clone, "config", "user.name", "Tester")
    commit(clone, {"LINT": "x\n"}, "committed straight to main")
    assert run.stop(cwd=str(clone))["decision"] == "block"


def test_the_repos_own_index_and_objects_are_never_written(start):
    run = start()
    run.write("draft.txt")
    before = run_git(run.repo, "status", "--porcelain"), run_git(run.repo, "count-objects")
    run.stop()
    assert (run_git(run.repo, "status", "--porcelain"), run_git(run.repo, "count-objects")) == before


def test_a_change_to_an_ignored_file_that_git_tracks_all_the_same_is_checked(start):
    run = start(LINT)
    run.write(".gitignore", "kept.txt\n")
    run.write("kept.txt")
    run_git(run.repo, "add", "--force", "kept.txt")
    run.stop()
    run.write("kept.txt", "changed\n")
    run.stop()
    assert run.verdicts == ["passed", "passed"]


def test_a_state_file_it_cannot_read_starts_the_count_again(start):
    run = start()
    run.write("LINT")
    red_stop.session_file(SESSION, "state").parent.mkdir()
    red_stop.session_file(SESSION, "state").write_text("not json")
    assert "send-back 1 of 3" in run.stop()["reason"]


class TestStart:
    """`stop_hook.py start` records where the run works and says whether the red stop will act."""

    @pytest.fixture
    def said(self, tmp_path):
        config = tmp_path / "claude"
        (config / "projects" / "p").mkdir(parents=True)
        (config / "projects" / "p" / f"{SESSION}.jsonl").write_text("")

        def ask(run: Run, root: Path = PLUGIN_ROOT, **environ) -> str:
            given = {"CLAUDE_CODE_SESSION_ID": SESSION, "CLAUDE_CONFIG_DIR": str(config), **environ}
            return red_stop.start("main", run.repo, given, root)

        return ask

    def test_it_names_the_gates_a_stop_runs_and_the_ones_it_leaves_out(self, start, said):
        assert said(start()) == "red stop: on, runs Lint, Types; not run at a stop: Suite"
        recorded = json.loads(red_stop.session_file(SESSION, "place").read_text())
        assert Path(recorded["tree"]).name == "work" and recorded["base"] == "main"

    def test_every_gate_fast_leaves_nothing_out(self, start, said):
        assert said(start(LINT)) == "red stop: on, runs Lint"

    def test_a_repo_with_it_off_says_off(self, start, said):
        assert said(start(limits="")) == "red stop: off"

    @pytest.mark.parametrize(
        ("gates", "environ", "why"),
        [
            ((SUITE,), {}, "marks no gate fast at the base"),
            ((LINT,), {"CLAUDE_CODE_SESSION_ID": "another"}, "keeps no transcript on disk"),
            ((LINT,), {"CLAUDE_CODE_SESSION_ID": ""}, "keeps no transcript on disk"),
        ],
        ids=["no fast gate", "no transcript", "no session id"],
    )
    def test_it_says_why_it_will_not_act(self, start, said, gates, environ, why):
        answer = said(start(*gates), **environ)
        assert answer.startswith("red stop: on in this repo, but not in force for this run: ") and why in answer

    @pytest.mark.parametrize("hooks", [None, {"hooks": {}}], ids=["no hooks file", "no Stop entry"])
    def test_ac20_an_install_with_no_stop_hook_says_so(self, start, said, tmp_path, hooks):
        root = tmp_path / "bare-install"
        (root / "hooks").mkdir(parents=True)
        if hooks is not None:
            (root / "hooks" / "hooks.json").write_text(json.dumps(hooks))
        assert "the installed compost ships no Stop hook" in said(start(LINT), root=root)

    def test_a_base_that_does_not_exist_is_an_error_and_leaves_the_red_stop_working(self, start, monkeypatch, capsys):
        run = start()
        run.write("LINT")
        monkeypatch.chdir(run.repo)
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)
        assert stop_hook.main(argv=["start", "--base", "origin/main"]) == 1
        assert "git merge-base failed" in capsys.readouterr().err
        assert run.stop()["decision"] == "block"

    def test_under_the_eval_switch_it_says_what_the_named_record_runs(self, switched, said):
        assert (
            said(switched, **{red_stop.SWITCH: str(switched.home.parent / "eval-record.md")})
            == "red stop: on, runs Lint"
        )
