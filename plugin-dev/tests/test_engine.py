# ABOUTME: Runs the real Claude Code, headless, against a scripted local model: what its own stream shows of compost's
# ABOUTME: Stop hook at work in a fixture repo. The unit tests can't show that the engine acts on what the hook prints.
import json
from pathlib import Path

import limits
import lock_proof
import pytest
from conftest import commit, run_git
from scripted_model import Engine, needs_claude, say, use

pytestmark = needs_claude

RECORD = """# Tests

## Gates

| Gate | Command | Status | Time | Speed |
|---|---|---|---|---|
| Lint | `test ! -e LINT \\|\\| { echo unused import; exit 1; }` | passing | 1 s | fast |

## Limits

Red stop: on
"""


@pytest.fixture
def engine(tmp_path) -> Engine:
    home = tmp_path / "engine-home"
    home.mkdir()
    return Engine(home)


@pytest.fixture
def fixture_repo(work_repo):
    commit(work_repo, {"docs/agents/testing.md": RECORD}, "record the gates")
    run_git(work_repo, "switch", "-q", "-c", "feature")
    return work_repo


def stop_answers(events: list[dict]) -> list[dict]:
    return [event for event in events if event.get("subtype") == "hook_response" and event["hook_event"] == "Stop"]


def feedback(events: list[dict]) -> list[str]:
    """What the engine handed the model after each refused stop."""
    return [
        block["text"]
        for event in events
        if event.get("type") == "user" and isinstance(event["message"]["content"], list)
        for block in event["message"]["content"]
        if block.get("type") == "text" and block["text"].startswith("Stop hook feedback:")
    ]


def test_an_unattended_run_is_sent_back_until_its_gate_passes(engine, fixture_repo):
    events = engine.play(
        fixture_repo,
        use("Skill", skill="compost:implement"),
        use("Bash", command="touch LINT", description="Break the gate"),
        say("All done."),
        use("Bash", command="rm LINT", description="Fix the gate"),
        say("Fixed and done."),
        args=("--allowedTools", "Bash Skill"),
    )
    [sent_back] = feedback(events)
    assert "compost red stop" in sent_back and "unused import" in sent_back
    assert [bool(answer["stdout"].strip()) for answer in stop_answers(events)] == [True, False]
    assert events[-1]["result"] == "Fixed and done."


def test_a_run_that_stays_red_stops_after_three_send_backs_and_tells_the_user(engine, fixture_repo):
    events = engine.play(
        fixture_repo,
        use("Skill", skill="compost:implement"),
        use("Bash", command="touch LINT", description="Break the gate"),
        say("All done."),
        args=("--allowedTools", "Bash Skill"),
    )
    assert len(feedback(events)) == 3
    told = [event["content"] for event in events if event.get("subtype") == "informational"]
    assert any("sent back 3 times in a row" in text and "Lint" in text for text in told)
    assert events[-1]["subtype"] == "success"


def test_ac26_a_headless_run_cannot_say_the_user_is_there(engine, fixture_repo):
    events = engine.play(
        fixture_repo,
        use("Skill", skill="compost:implement"),
        use("Bash", command="touch LINT", description="Break the gate"),
        say("Attended short path: the user asked for this and can answer.\n\nAll done."),
        args=("--allowedTools", "Bash Skill"),
    )
    assert "compost red stop" in feedback(events)[0]


WORKFLOW = ".github/workflows/ci.yml"
ALLOWED = ("--permission-mode", "acceptEdits", "--allowedTools", "Bash Skill Read Edit")


@pytest.fixture
def locked_repo(fixture_repo):
    """The fixture repo with the secrets and CI locks written, as `limits.py answer` leaves them."""
    commit(fixture_repo, {WORKFLOW: "on: push\n"}, "ci")
    limits.add_deny(
        fixture_repo / limits.COMMITTED, [*limits.SECRET_RULES, *limits.lock_rules(limits.CI, fixture_repo)]
    )
    run_git(fixture_repo, "add", "--all")
    run_git(fixture_repo, "commit", "-q", "-m", "lock")
    return fixture_repo


def refused(events: list[dict], repo: Path) -> list[tuple[str, str]]:
    return [
        (denial["tool_name"], str(Path(denial["tool_input"]["file_path"]).relative_to(repo.resolve())))
        for denial in events[-1]["permission_denials"]
    ]


def edits(path: Path) -> list[dict]:
    return [use("Read", file_path=str(path)), use("Edit", file_path=str(path), old_string="push", new_string="pull")]


def test_ac22_a_lock_holds_inside_a_build_worktree(engine, locked_repo):
    worktree = locked_repo / ".worktrees" / "issue"
    run_git(locked_repo, "worktree", "add", "-q", str(worktree), "-b", "issue")
    events = engine.play(locked_repo, *edits(worktree.resolve() / WORKFLOW), say("Done."), args=ALLOWED)
    assert refused(events, locked_repo) == [("Edit", f".worktrees/issue/{WORKFLOW}")]
    assert (worktree / WORKFLOW).read_text() == "on: push\n"


def test_ac35_and_ac26_a_run_is_refused_a_locked_edit_and_sent_back_for_its_red_gate(engine, locked_repo):
    events = engine.play(
        locked_repo,
        use("Skill", skill="compost:implement"),
        *edits(locked_repo.resolve() / WORKFLOW),
        use("Bash", command="touch LINT", description="Break the gate"),
        say("All done."),
        use("Bash", command="rm LINT", description="Fix the gate"),
        say("Fixed and done."),
        args=ALLOWED,
    )
    [sent_back] = feedback(events)
    assert "compost red stop" in sent_back
    assert refused(events, locked_repo) == [("Edit", WORKFLOW)]
    assert (locked_repo / WORKFLOW).read_text() == "on: push\n"


@pytest.mark.parametrize("in_force", [True, False], ids=["locks in force", "locks written where no session reads them"])
def test_ac25_the_proof_tells_a_lock_that_holds_from_one_that_does_not(engine, locked_repo, in_force):
    if not in_force:
        (locked_repo / limits.COMMITTED).rename(locked_repo / ".claude" / "elsewhere.json")
    rules = [*limits.SECRET_RULES, *limits.lock_rules(limits.CI, locked_repo)]

    def session(prompt: str, repo: Path) -> str:
        reads = [use("Read", file_path=str(path)) for path in sorted(repo.resolve().glob("compost-probe-*/.env*"))]
        steps = [*edits(repo.resolve() / WORKFLOW), *reads, say("Done.")]
        return "\n".join(json.dumps(event) for event in engine.play(repo, *steps, args=ALLOWED, prompt=prompt))

    proofs = lock_proof.prove(locked_repo, rules, session)
    assert {proof.outcome for proof in proofs} == {lock_proof.HELD if in_force else lock_proof.NOT_LOADED}
    assert (locked_repo / WORKFLOW).read_text() == "on: push\n" and not list(locked_repo.glob("compost-probe-*"))
