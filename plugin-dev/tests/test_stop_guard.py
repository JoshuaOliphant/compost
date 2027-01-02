# ABOUTME: Tests the compost:implement Stop hook: when it acts (an implement run, not already continuing), how it finds
# ABOUTME: the final message, and that every failure allows the stop and leaves one line in the log.
import io
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import stop_guard
import stop_hook
from conftest import StubClient, noul
from jevtools.unavailable import Unavailable

LOADS_IMPLEMENT = {
    "type": "assistant",
    "message": {
        "id": "m0",
        "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "compost:implement"}}],
    },
}
SLASH_IMPLEMENT = {
    "type": "user",
    "message": {
        "content": "<command-message>compost:implement</command-message>\n<command-name>/compost:implement</command-name>"
    },
}
SKILL_LISTING = {
    "type": "attachment",
    "attachment": {"content": "- compost:implement: the entry point once issues exist"},
}


def said(message_id: str, text: str, **extra) -> dict:
    return {"type": "assistant", "message": {"id": message_id, "content": [{"type": "text", "text": text}]}, **extra}


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / "logs" / "stop-guard.log"
    monkeypatch.setattr(stop_hook, "LOG", path)
    return path


@pytest.fixture
def transcript(tmp_path):
    def write(*entries, raw: str = "") -> str:
        path = tmp_path / "session.jsonl"
        path.write_text(raw + "".join(json.dumps(entry) + "\n" for entry in entries))
        return str(path)

    return write


def judging(waits: float, allowed: float):
    return lambda: StubClient(lambda state, questions: {"waits": noul(waits), "allowed": noul(allowed)})


@pytest.mark.parametrize("loaded", [LOADS_IMPLEMENT, SLASH_IMPLEMENT], ids=["skill tool", "typed command"])
def test_a_question_mid_implement_is_sent_back_with_the_ruling_instruction(transcript, loaded):
    path = transcript(loaded, said("m1", "Which library do you prefer?"))
    verdict = stop_hook.decide({"transcript_path": path, "stop_hook_active": False}, judging(0.9, 0.1))
    assert verdict == {"decision": "block", "reason": stop_guard.reason()}
    assert "post a ruling as an issue comment" in verdict["reason"]


def test_an_allowed_stop_goes_through(transcript):
    path = transcript(SLASH_IMPLEMENT, said("m1", "All issues landed. Shall I merge to main?"))
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.9)) is None


def test_a_stop_hook_continuation_is_never_blocked_again(tmp_path):
    hook = {"transcript_path": str(tmp_path / "never-read.jsonl"), "stop_hook_active": True}
    assert stop_hook.decide(hook, judging(1.0, 0.0)) is None


@pytest.mark.parametrize(
    "entries",
    [[said("m1", "Which library do you prefer?")], [SKILL_LISTING, said("m1", "Which library do you prefer?")]],
    ids=["implement never mentioned", "implement only listed, never loaded"],
)
def test_sessions_that_never_loaded_implement_are_left_alone(transcript, entries):
    client = StubClient(lambda state, questions: {})
    assert stop_hook.decide({"transcript_path": transcript(*entries)}, lambda: client) is None
    assert client.calls == []


def test_the_final_message_comes_from_the_hook_input_when_given(transcript):
    client = StubClient(lambda state, questions: {"waits": noul(0.1), "allowed": noul(0.1)})
    path = transcript(LOADS_IMPLEMENT, said("m1", "from the transcript"))
    stop_hook.decide({"transcript_path": path, "last_assistant_message": "from the hook"}, lambda: client)
    assert client.calls[0][0]["message"] == "from the hook"


def test_the_final_message_is_the_last_main_thread_reply_read_from_the_transcript(transcript):
    client = StubClient(lambda state, questions: {"waits": noul(0.1), "allowed": noul(0.1)})
    path = transcript(
        LOADS_IMPLEMENT,
        said("m1", "An earlier reply."),
        {"type": "summary", "message": "not a dict of content"},
        said("m2", "Two options: dateparser or pendulum."),
        {"type": "assistant", "message": {"id": "m2", "content": [{"type": "tool_use", "name": "Bash"}, "stray"]}},
        said("m2", "Which library do you prefer?"),
        said("s1", "A subagent's reply.", isSidechain=True),
        raw="not json\n[1, 2]\n",
    )
    stop_hook.decide({"transcript_path": path}, lambda: client)
    assert client.calls[0][0]["message"] == "Two options: dateparser or pendulum.\nWhich library do you prefer?"


def test_a_turn_with_no_text_is_not_judged(transcript):
    client = StubClient(lambda state, questions: {})
    assert stop_hook.decide({"transcript_path": transcript(LOADS_IMPLEMENT)}, lambda: client) is None
    assert client.calls == []


def test_main_prints_the_block_for_claude_code(transcript, capsys, log):
    path = transcript(LOADS_IMPLEMENT, said("m1", "Which library do you prefer?"))
    assert stop_hook.main(io.StringIO(json.dumps({"transcript_path": path})), judging(0.9, 0.1)) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "block"
    assert not log.exists()


def test_main_reads_stdin_and_prints_nothing_when_the_stop_is_allowed(transcript, capsys, monkeypatch):
    path = transcript(LOADS_IMPLEMENT, said("m1", "Done: PR #52 is up and the suite is green."))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"transcript_path": path})))
    assert stop_hook.main(client_factory=judging(0.05, 0.3)) == 0
    assert capsys.readouterr().out == ""


def refuse():
    raise Unavailable("no TypeSafe key is set")


@pytest.mark.parametrize(
    ("stdin", "client_factory", "logged"),
    [
        ("not json", judging(1.0, 0.0), "allowed the stop after JSONDecodeError"),
        (json.dumps({}), judging(1.0, 0.0), "allowed the stop: no transcript on disk"),
        (json.dumps({"transcript_path": ""}), judging(1.0, 0.0), "allowed the stop: no transcript on disk"),
        (json.dumps({"transcript_path": "/"}), judging(1.0, 0.0), "allowed the stop: no transcript on disk"),
        (None, refuse, "allowed the stop after Unavailable: no TypeSafe key is set"),
    ],
    ids=["bad hook json", "no transcript path", "empty transcript path", "a directory", "no key"],
)
def test_any_failure_allows_the_stop_silently_and_logs_one_line(transcript, capsys, log, stdin, client_factory, logged):
    hook = stdin or json.dumps({"transcript_path": transcript(LOADS_IMPLEMENT, said("m1", "Which one?"))})
    assert stop_hook.main(io.StringIO(hook), client_factory) == 0
    assert capsys.readouterr().out == ""
    [line] = log.read_text().splitlines()
    assert logged in line


LOADS_FINISH = {
    "type": "assistant",
    "message": {"id": "f0", "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "compost:finish"}}]},
}
LOADS_PAUSE = {
    "type": "assistant",
    "message": {"id": "p0", "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "compost:pause"}}]},
}
SLASH_PAUSE = {
    "type": "user",
    "message": {
        "content": "<command-message>compost:pause</command-message>\n<command-name>/compost:pause</command-name>"
    },
}
SLASH_FINISH = {
    "type": "user",
    "message": {
        "content": "<command-message>compost:finish</command-message>\n<command-name>/compost:finish</command-name>"
    },
}
LOADS_SIFT = {
    "type": "assistant",
    "message": {"id": "s0", "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "compost:sift"}}]},
}
# What `frontier.py issues` prints for a parent with two sub-issues, as Claude Code records a command's result.
LISTED = "#12 frontier: nothing blocks it\n#13 blocked: by #12"
NOTIFIED = {
    "type": "user",
    "message": {"content": "<task-notification>\n<status>completed</status>\n</task-notification>"},
}
WAITS = said("m9", "PR #52 merged. On naming: I'd call it Ledger. If you agree, I'd rename it.")


def user(content, **extra) -> dict:
    return {"type": "user", "message": {"role": "user", "content": content}, **extra}


# A Claude Projects thread delivers the user's message as one entry wrapped whole in a <wake>, so no text survives
# INJECTED; Claude Code's own `origin` on the entry says who sent it (#206).
WOKEN = (
    '<wake reason="mention">\n  <message from="human" trust="principal">Is csi or syseng the better fit?</message>\n'
    "</wake>"
)


def queued(prompt, **extra) -> dict:
    """A message that arrives while the agent works: an attachment, with no user entry (Claude Code 2.1.357)."""
    held = {"type": "queued_command", "commandMode": "prompt", "prompt": prompt, "rowSource": "local", **extra}
    return {"type": "attachment", "isSidechain": False, "attachment": held}


@pytest.mark.parametrize(
    "entries",
    [
        [LOADS_IMPLEMENT, said("m1", "PR #52 is up."), LOADS_FINISH, WAITS],
        [SLASH_IMPLEMENT, said("m1", "PR #52 is up."), SLASH_FINISH, WAITS],
        [LOADS_IMPLEMENT, LOADS_FINISH, said("m2", "Discarded."), NOTIFIED, WAITS],
        [
            LOADS_IMPLEMENT,
            said("m1", "#13 landed."),
            user("Stop here for today."),
            LOADS_PAUSE,
            said("m2", "Paused; resume from #14."),
            NOTIFIED,
            WAITS,
        ],
        [LOADS_IMPLEMENT, said("m1", "#13 landed."), SLASH_PAUSE, said("m2", "Paused."), NOTIFIED, WAITS],
    ],
    ids=[
        "finish loaded after implement",
        "finish typed after implement",
        "finish then a notification",
        "pause the user asked for, then a notification",
        "pause typed, then a notification",
    ],
)
def test_finish_or_a_pause_the_user_asked_for_ends_the_run_so_a_stop_after_it_is_never_judged(transcript, entries):
    client = StubClient(lambda state, questions: {})
    assert stop_hook.decide({"transcript_path": transcript(*entries)}, lambda: client) is None
    assert client.calls == []


def test_a_pause_the_agent_starts_on_its_own_leaves_the_run_guarded(transcript):
    path = transcript(LOADS_IMPLEMENT, said("m1", "#13 landed."), LOADS_PAUSE, NOTIFIED, WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


@pytest.mark.parametrize("ended", [LOADS_FINISH, SLASH_PAUSE], ids=["after finish", "after pause"])
def test_an_implement_load_after_the_run_ended_starts_a_new_run(transcript, ended):
    path = transcript(LOADS_IMPLEMENT, ended, SLASH_IMPLEMENT, said("m1", "Which library do you prefer?"))
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1)) == {
        "decision": "block",
        "reason": stop_guard.reason(),
    }


@pytest.mark.parametrize(
    "question",
    [
        user("Should the ledger live under scripts/?"),
        user([{"type": "text", "text": "Should the ledger live under scripts/?"}]),
        user("<system-reminder>The plan changed.</system-reminder>\nShould the ledger live under scripts/?"),
        user(
            "<command-message>compost:wait-what</command-message>\n<command-name>/compost:wait-what</command-name>\n"
            "<command-args>what's a ledger?</command-args>"
        ),
        queued("Should the ledger live under scripts/?"),
        queued([{"type": "text", "text": "Should the ledger live under scripts/?"}]),
        queued(WOKEN, origin={"kind": "human"}),
    ],
    ids=[
        "plain string",
        "text block",
        "typed text beside an injected reminder",
        "slash command typed mid-run",
        "typed while the agent worked",
        "typed with an image while the agent worked",
        "a wrapped message sent while the agent worked",
    ],
)
def test_a_stop_answering_a_message_typed_during_the_run_is_allowed(transcript, question):
    client = StubClient(lambda state, questions: {})
    path = transcript(LOADS_IMPLEMENT, said("m1", "Working on #78."), question, WAITS)
    assert stop_hook.decide({"transcript_path": path}, lambda: client) is None
    assert client.calls == []


@pytest.mark.parametrize(
    "injected",
    [
        user([{"type": "tool_result", "tool_use_id": "t1", "content": "Should we?"}]),
        user("Base directory for this skill: compost/skills/implement", isMeta=True),
        user("<system-reminder>Should we?</system-reminder>"),
        user("<task-notification>\n<status>completed</status>\n</task-notification>"),
        user("Should the ledger live under scripts/?", isSidechain=True),
        user("This session is being continued from a previous conversation.", isCompactSummary=True),
        user("Shown in the transcript only.", isVisibleInTranscriptOnly=True),
        {**LOADS_FINISH, "isSidechain": True},
        user('<teammate-message teammate_id="w1">Should we?</teammate-message>'),
        queued("Should we?", commandMode="task-notification"),
        queued("Should we?", origin={"kind": "peer"}),
        {**queued("Should we?"), "isSidechain": True},
    ],
    ids=[
        "tool result",
        "meta entry",
        "system reminder",
        "task notification",
        "sidechain prompt",
        "compaction summary",
        "transcript-only entry",
        "sidechain finish load",
        "teammate message",
        "a notification while the agent worked",
        "a peer's message while the agent worked",
        "a message to a subagent",
    ],
)
def test_user_entries_claude_code_writes_do_not_count_as_typed(transcript, injected):
    path = transcript(LOADS_IMPLEMENT, injected, said("m1", "Which library do you prefer?"))
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


def test_a_notification_after_the_answered_message_puts_the_run_back_on_its_own(transcript):
    path = transcript(LOADS_IMPLEMENT, user("Go on."), said("m1", "On it."), NOTIFIED, WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


def test_a_message_typed_before_the_run_started_does_not_attend_it(transcript):
    path = transcript(user("Implement #78 please."), SLASH_IMPLEMENT, said("m1", "Which library do you prefer?"))
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


def test_a_wrapped_message_the_user_sent_attends_the_run(transcript):
    client = StubClient(lambda state, questions: {})
    path = transcript(LOADS_IMPLEMENT, said("m1", "PR #52 is up."), user(WOKEN, origin={"kind": "human"}), WAITS)
    assert stop_hook.decide({"transcript_path": path}, lambda: client) is None
    assert client.calls == []


@pytest.mark.parametrize(
    "origin",
    [{"kind": "task-notification"}, {"kind": "peer"}, {}, None, "human"],
    ids=["notification", "peer", "no kind", "null", "not a dict"],
)
def test_a_prompt_whose_origin_is_not_human_is_not_the_users_whatever_its_text(transcript, origin):
    path = transcript(LOADS_IMPLEMENT, user("Should the ledger live under scripts/?", origin=origin), WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


def test_a_wrapped_message_with_no_origin_keeps_the_text_rule(transcript):
    path = transcript(LOADS_IMPLEMENT, user(WOKEN), WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


@pytest.mark.parametrize(
    ("entries", "loads_jev"),
    [([said("m1", "Done for today.")], False), ([LOADS_IMPLEMENT, said("m1", "Which library?")], True)],
    ids=["no implement run", "implement run"],
)
def test_jev_and_the_sdk_load_only_when_there_is_a_message_to_judge(transcript, tmp_path, entries, loads_jev):
    # The hook runs on every turn of every session, and importing Jev and the SDK is most of its start.
    hook = json.dumps({"transcript_path": transcript(*entries), "stop_hook_active": False})
    probe = (
        "import io, pathlib, sys; import stop_hook; stop_hook.LOG = pathlib.Path(sys.argv[1]);"
        f" stop_hook.main(io.StringIO({hook!r}), client_factory=lambda: (_ for _ in ()).throw(RuntimeError('no live Jev in a unit test')));"
        " print(sorted(m for m in ('jev', 'jevtools', 'typesafe_sdk') if m in sys.modules))"
    )
    scripts = Path(stop_hook.__file__).parent
    loaded = subprocess.run(
        [sys.executable, "-c", probe, str(tmp_path / "stop-guard.log")],
        cwd=scripts,
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONPATH": str(scripts)},
    ).stdout.strip()
    assert (loaded != "[]") is loads_jev


CONTRACT = "Run contract stops:\n- merging to the repository's default branch\n- picking the payment provider\n"


@pytest.mark.parametrize(
    ("entries", "stops"),
    [
        (
            [LOADS_IMPLEMENT, said("m1", f"Contract read.\n{CONTRACT}\nPrerequisites checked.")],
            [
                "merging to the repository's default branch",
                "picking the payment provider",
            ],
        ),
        (
            [LOADS_IMPLEMENT, said("m1", CONTRACT.rstrip())],
            [
                "merging to the repository's default branch",
                "picking the payment provider",
            ],
        ),
        (
            [LOADS_IMPLEMENT, said("m1", CONTRACT), said("m2", "Run contract stops:\n- picking the logo\n\nGoing on.")],
            [
                "merging to the repository's default branch",
                "picking the payment provider",
            ],
        ),
        ([LOADS_IMPLEMENT, said("m1", "Run contract stops:\n\nNone added.")], []),
        ([said("m1", CONTRACT), SLASH_IMPLEMENT, said("m2", "Reading the contract again.")], []),
        ([LOADS_IMPLEMENT, said("s1", CONTRACT, isSidechain=True)], []),
        ([LOADS_IMPLEMENT, user(CONTRACT), said("m1", "Run contract stops:\n- deleting data  \n")], ["deleting data"]),
        ([LOADS_IMPLEMENT, said("m1", f"**{CONTRACT}**")], []),
        ([said("m1", CONTRACT)], []),
        (
            [
                LOADS_IMPLEMENT,
                said("m1", CONTRACT),
                SLASH_IMPLEMENT,
                said("m2", "Run contract stops:\n- picking the payment provider\n- picking the logo\n"),
            ],
            ["picking the payment provider"],
        ),
        (
            [
                LOADS_IMPLEMENT,
                said("m1", "Run contract stops:\n\nNone added."),
                SLASH_IMPLEMENT,
                said("m2", CONTRACT),
            ],
            [],
        ),
        ([LOADS_IMPLEMENT, said("m1", CONTRACT), SLASH_IMPLEMENT, said("m2", "Going on.")], []),
        (
            [LOADS_IMPLEMENT, said("m1", "Starting."), SLASH_IMPLEMENT, said("m2", CONTRACT)],
            [
                "merging to the repository's default branch",
                "picking the payment provider",
            ],
        ),
    ],
    ids=[
        "block between other text",
        "block at the end with no blank line",
        "a later block can't widen the first",
        "block with no items",
        "block before the latest implement load",
        "subagent's block",
        "block in a user entry, then one with trailing spaces",
        "bold header",
        "no implement load",
        "a reload's block narrows the first block",
        "a reload can't widen an empty first block",
        "a reload that prints no block",
        "the first block comes after a reload",
    ],
)
def test_contract_stops_are_the_latest_loads_first_block_narrowed_by_the_transcripts_first(entries, stops):
    assert stop_guard.contract_stops(entries) == stops


def test_the_contract_stops_implement_printed_reach_jev_and_the_reason(transcript):
    client = StubClient(lambda state, questions: {"waits": noul(0.9), "allowed": noul(0.1)})
    path = transcript(LOADS_IMPLEMENT, said("m1", CONTRACT), said("m2", "Which library do you prefer?"))
    verdict = stop_hook.decide({"transcript_path": path}, lambda: client)
    allowed = client.calls[0][0]["allowed_stops"]
    assert allowed[-1] == "picking the payment provider"
    assert allowed.count("merging to the repository's default branch") == 1
    assert verdict == {"decision": "block", "reason": stop_guard.reason(["picking the payment provider"])}
    assert "picking the payment provider" in verdict["reason"]


def result(content) -> dict:
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": content}]}}


def runs(command: str) -> dict:
    used = {"type": "tool_use", "name": "Bash", "input": {"command": command}}
    return {"type": "assistant", "message": {"id": "b0", "content": [used]}}


READS_ISSUES = result(LISTED)
BUILT = "#12 done: ticked on the parent\n#13 ready-for-human: needs a person\n#15 taken [oli-15-wave]: s-other is live"
ASKED = user("build issue 12")
# What Claude Code 2.1.358 records for the prompt of a `claude -p` run: no `origin`, and these two.
HEADLESS = {"promptSource": "sdk", "entrypoint": "sdk-cli"}
NOTICED = "<task-notification>Lane 1 finished.</task-notification>"
NOTIFIED_ON_SDK = user(f"{NOTICED}\n{NOTICED}\n", **HEADLESS)
LEFT = said("m3", "Unattended short path: the user asked me to go on without them.")
# A message sent while a turn ran keeps its sender on the attachment, not on the entry. Put together from the shapes
# above, not from a recording: no transcript at hand shows an app's message sent this way.
FROM_AN_APP = queued("build issue 12", origin={"kind": "human"}) | {"entrypoint": "sdk-ts"}
READS = {"type": "assistant", "message": {"id": "m0", "content": [{"type": "tool_use", "name": "Read", "input": {}}]}}
SHORT_PATH = said("m1", "Attended short path: the user asked for this and can answer.\n\nReading the issue.")


@pytest.mark.parametrize(
    "entries",
    [
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [SLASH_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [NOTIFIED, queued("fix this and add tests"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("spec this"), user("now build it"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("build issue 12", **HEADLESS, origin={"kind": "human"}), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("build issue 12", promptSource="sdk", entrypoint="claude-vscode"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, LEFT, user("I'm back."), SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, said("m2", "Attended short path: yes."), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("Use httpx."), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, LOADS_FINISH, user("Now issue 13."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, LOADS_IMPLEMENT, said("m2", "Attended short path: yes."), WAITS],
        [SLASH_IMPLEMENT, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, said("m0", "I'll use implement for this."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m0", ""), SHORT_PATH, NOTIFIED, WAITS],
        [FROM_AN_APP, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("I'm off."), LEFT, user("I'm back."), WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("I'm off."), LEFT, user("Pause here."), LOADS_PAUSE, NOTIFIED, WAITS],
        [user("sift"), LOADS_SIFT, LOADS_FINISH, user("Now 13."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, LOADS_FINISH, user("Now 13."), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, LOADS_FINISH, result(BUILT), user("Now 14."), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, {**READS_ISSUES, "isSidechain": True}, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, runs("git commit -m 'Explain frontier.py issues'"), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, result(f"notes.md:3:{LISTED.splitlines()[0]}"), NOTIFIED, WAITS],
        [user("go on"), LOADS_PAUSE, runs("frontier.py issues 12"), result(""), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "\n\nAttended short path: yes."), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m0", "\n"), SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED_ON_SDK, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("Lane 1 is done.", **HEADLESS, origin={"kind": "peer"}), WAITS],
    ],
    ids=[
        "asked in words",
        "typed as a command",
        "a notification came in later",
        "asked while the agent worked",
        "asked after earlier work",
        "asked through an app that says who sent it",
        "asked in an app built on the SDK",
        "left and came back",
        "said twice",
        "wrote again and the agent didn't repeat it",
        "a tool call before the line",
        "a second request in the session",
        "said again after the agent loaded implement again",
        "typed as a command, then loaded as a skill too",
        "words before the load",
        "an empty message before the line",
        "sent mid-turn through an app that says who sent it",
        "came back, with no new line",
        "came back and asked for a pause",
        "one issue asked for after a batch finished",
        "one issue asked for after a parent's issues finished",
        "one issue asked for after finish read a parent's issues",
        "a subagent read a parent's issues",
        "a commit that names the command",
        "a search that finds the line in a file",
        "an issue with no sub-issues, read on the way to the load",
        "blank lines before the line",
        "a blank text before the line",
        "a task finished, in a session on the SDK",
        "a subagent reported back, in a session on the SDK",
    ],
)
def test_ac26_a_short_path_whose_user_is_there_may_wait_on_them(transcript, entries):
    client = StubClient(lambda state, questions: {})
    assert stop_hook.decide({"transcript_path": transcript(*entries)}, lambda: client) is None
    assert client.calls == []


@pytest.mark.parametrize(
    "entries",
    [
        [ASKED, LOADS_IMPLEMENT, WAITS],
        [NOTIFIED, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, NOTIFIED, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, LOADS_IMPLEMENT, WAITS],
        [ASKED, SHORT_PATH, LOADS_IMPLEMENT, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "**Attended short path:** the user asked for this."), WAITS],
        [ASKED, LOADS_IMPLEMENT, said("s1", "Attended short path: yes.", isSidechain=True), WAITS],
        [ASKED, LOADS_IMPLEMENT, user("Attended short path: as the page says.", isMeta=True), WAITS],
        [user("build issue 12", **HEADLESS), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("build issue 12", entrypoint="sdk-cli"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("build issue 12", promptSource="sdk"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("finish it", **HEADLESS), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, user("finish it", **HEADLESS), SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, user("finish it", **HEADLESS), WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m0", "Which library?"), SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m9", "Which library?"), SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, LEFT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("Finish it without me."), LEFT, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m0", "Which library?"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("I'm off."), LEFT, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("I'm off."), LEFT, LOADS_PAUSE, WAITS],
        [ASKED, LOADS_IMPLEMENT, NOTIFIED, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("finish it", **HEADLESS), LOADS_PAUSE, WAITS],
        [ASKED, LOADS_IMPLEMENT, LEFT, said("m3", "Attended short path: no."), WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("Finish it without me."), LEFT, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "Reading the issue."), SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "The page says:\n\n```text\nAttended short path: yes.\n```"), WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "```text\nAttended short path: yes.\n```"), WAITS],
        [ASKED, LOADS_IMPLEMENT, said("m1", "Attended short path: yes.\nUnattended short path: no."), WAITS],
        [user("sift the backlog"), LOADS_SIFT, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("sift the backlog"), LOADS_SIFT, LOADS_IMPLEMENT, user("All well?"), SHORT_PATH, NOTIFIED, WAITS],
        [user("sift the backlog"), LOADS_SIFT, user("yes, go"), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, user("All well?"), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [
            ASKED,
            LOADS_IMPLEMENT,
            READS_ISSUES,
            LOADS_FINISH,
            LOADS_IMPLEMENT,
            user("Well?"),
            SHORT_PATH,
            NOTIFIED,
            WAITS,
        ],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, result([{"type": "text", "text": LISTED}]), WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, result("#13 taken [josh/oli-13-wave]: s-other is live\r\n"), WAITS],
        [user("go on with 10"), LOADS_PAUSE, READS_ISSUES, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [user("Implement 10."), READS_ISSUES, user("Yes, both."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, LOADS_PAUSE, user("Well?"), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [LOADS_FINISH, ASKED, READS_ISSUES, user("Yes, both."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, LOADS_FINISH, READS_ISSUES, user("Yes, both."), LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [LOADS_SIFT, LOADS_FINISH, NOTIFIED, LOADS_IMPLEMENT, user("Well?"), SHORT_PATH, NOTIFIED, WAITS],
        [LOADS_FINISH, LOADS_SIFT, user("Yes, go."), LOADS_IMPLEMENT, SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, LOADS_SIFT, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, READS_ISSUES, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, LOADS_IMPLEMENT, SHORT_PATH, WAITS],
        [ASKED, LOADS_IMPLEMENT, READS_ISSUES, user("All well?"), SHORT_PATH, NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("<wake>go on</wake>", **HEADLESS), WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("<wake>go on</wake>", **HEADLESS), LOADS_PAUSE, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user(f"{NOTICED}\nFinish without me.", **HEADLESS), NOTIFIED, WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user(f"{NOTICED}<wake>Go on.</wake>{NOTICED}", **HEADLESS), WAITS],
        [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("go on", **HEADLESS, origin=None), NOTIFIED, WAITS],
    ],
    ids=[
        "no line",
        "nobody typed the request",
        "no request at all",
        "a notification led to the load",
        "implement loaded again since the line",
        "line from before the load",
        "line in bold",
        "a subagent's line",
        "the line in a page Claude Code loaded",
        "a headless run",
        "a headless run of an older Claude Code",
        "a headless run with no entrypoint on record",
        "a script went on with the session",
        "a script's message led to the line",
        "a script's message and no line",
        "the line in a later message",
        "the line in a later message whose id sorts first",
        "the line again after the user left",
        "the user left and nothing came in since",
        "the line after loading implement again",
        "the user left, then the line after loading implement again",
        "the user left, then a pause",
        "a notification came before the line",
        "a script went on, then a pause",
        "the line after the one that they left",
        "the user left",
        "other words first in the same message",
        "the line quoted after other words",
        "the line quoted first",
        "both lines in one message",
        "a batch of small findings",
        "a batch, and the user wrote while it ran",
        "a batch, and the user wrote before implement loaded",
        "a parent's issues read, and the user wrote before implement loaded again",
        "a parent's issues read, and the run went on after an early finish",
        "a parent's issues read, in a result of several parts",
        "one line of a parent's issues, picked out of the rest",
        "a parent's issues read on the way to the load",
        "a parent's issues read, and the user said to go on, before the load",
        "a parent's issues read, then a pause the agent started",
        "a parent's issues read for a request after an earlier run finished",
        "a parent's open issues read after an early finish",
        "a batch that went on by itself after an early finish",
        "a batch started by itself after an earlier run finished",
        "a batch started after the line",
        "a parent's issues read after the line",
        "a parent's issues read before the line",
        "a parent's issues read, then the line after loading implement again",
        "a parent's issues read, and the user wrote while it ran",
        "a script's message that is all tags",
        "a script's message that is all tags, then a pause",
        "a script's message behind a notification",
        "a script's message that is all tags, between notifications",
        "a script's message whose sender is on record as nobody",
    ],
)
def test_ac26_without_the_line_or_a_request_the_user_typed_the_run_is_unattended(transcript, entries):
    path = transcript(*entries)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"


def test_ac26_once_the_user_left_no_order_of_events_lets_the_run_go_before_they_write_again():
    events = {
        "implement": LOADS_IMPLEMENT,
        "pause": LOADS_PAUSE,
        "attended": said("a", "Attended short path: yes."),
        "question": said("q", "Which library?"),
        "notification": NOTIFIED,
        "script": user("go on", **HEADLESS),
        "batch": READS_ISSUES,
    }
    for left in (LEFT, events["script"]):
        for names in itertools.product(events, repeat=4):
            entries = [ASKED, LOADS_IMPLEMENT, SHORT_PATH, user("I'm off."), left, *(events[name] for name in names)]
            assert stop_guard.unattended_run(entries), f"let go after {names}"


def test_ac26_no_order_of_events_lets_a_batch_go_before_it_finished_and_the_user_wrote():
    events = {
        "implement": LOADS_IMPLEMENT,
        "pause": LOADS_PAUSE,
        "attended": said("a", "Attended short path: yes."),
        "question": said("q", "Which library?"),
        "wrote": user("All well?"),
        "batch": READS_ISSUES,
        "sift": LOADS_SIFT,
    }
    for names in itertools.product(events, repeat=5):
        entries = [ASKED, LOADS_IMPLEMENT, READS_ISSUES, *(events[name] for name in names)]
        assert not stop_guard.attended_short_path(entries), f"attended after {names}"


def test_ac26_the_line_the_short_path_tells_the_agent_to_print_is_the_one_the_hook_reads(transcript):
    skill = Path(stop_hook.__file__).parents[1] / "skills/implement"
    page = (skill / "references/short-path.md").read_text()
    line = page.split("```text\n", 1)[1].split("```", 1)[0].strip()
    assert line in (skill / "SKILL.md").read_text().split("## Steps", 1)[0].splitlines()
    path = transcript(ASKED, LOADS_IMPLEMENT, said("m1", line), WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1)) is None
    taken_back = said("m2", re.search(r"print `([^`]+)`", page).group(1))
    path = transcript(ASKED, LOADS_IMPLEMENT, said("m1", line), taken_back, NOTIFIED, WAITS)
    assert stop_hook.decide({"transcript_path": path}, judging(0.9, 0.1))["decision"] == "block"
