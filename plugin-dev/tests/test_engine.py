# ABOUTME: Runs the real Claude Code, headless, against a scripted local model: what its own stream shows of compost's
# ABOUTME: Stop hook at work in a fixture repo. The unit tests can't show that the engine acts on what the hook prints.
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
