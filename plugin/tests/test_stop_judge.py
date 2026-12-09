# ABOUTME: Tests the stop guard's claude -p judge: what it sends (state, flags, environment, model) and how it reads
# ABOUTME: the answer into a verdict, and that a call with no verdict raises so the hook allows the stop.
import json
import sys
from types import SimpleNamespace

import pytest
import stop_judge


class Claude:
    """A stand-in for subprocess.run on `claude -p`: records the call and prints the given result JSON."""

    def __init__(self, out: dict):
        self.out = out
        self.calls: list[dict] = []

    def __call__(self, command, **kwargs):
        self.calls.append({"command": command, **kwargs})
        return SimpleNamespace(stdout=json.dumps(self.out))


def answer(waits: float, allowed: float, cost: float = 0.0003) -> dict:
    return {"structured_output": {"waits": waits, "allowed": allowed}, "total_cost_usd": cost}


@pytest.mark.parametrize(
    ("waits", "allowed", "block"),
    [(1.0, 0.5, True), (0.99, 0.5, False), (1.4, -0.2, True)],
    ids=["at threshold", "just under", "clamped to 0..1"],
)
def test_the_verdict_blocks_a_wait_outside_the_allowed_stops(monkeypatch, waits, allowed, block):
    monkeypatch.delenv("COMPOST_STOP_GUARD_MODEL", raising=False)
    claude = Claude(answer(waits, allowed))
    verdict = stop_judge.judge("Which library do you prefer?", [], run=claude)
    clamped_waits, clamped_allowed = min(max(waits, 0), 1), min(max(allowed, 0), 1)
    assert {key: verdict[key] for key in ("block", "score", "waits", "allowed", "model", "cost_usd")} == {
        "block": block,
        "score": round(clamped_waits * (1 - clamped_allowed), 3),
        "waits": clamped_waits,
        "allowed": clamped_allowed,
        "model": "claude-haiku-5-5",
        "cost_usd": 0.0003,
    }


def test_the_judge_sees_the_runs_stops_and_the_messages_end_in_a_bare_claude(monkeypatch):
    monkeypatch.setattr(stop_judge, "MESSAGE_CHARS", 8)
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("COMPOST_STOP_GUARD_MODEL", "claude-sonnet-5-5")
    claude = Claude(answer(0.9, 0.1))
    contract = [stop_judge.IRREVERSIBLE_STOPS[0], "picking the payment provider", "picking the payment provider"]
    stop_judge.judge("  report... Which one?  ", contract, run=claude)
    [call] = claude.calls
    command = call["command"]
    state = json.loads(command[2].split("State:\n", 1)[1].split("\n\nwaits:", 1)[0])
    assert state["message"] == "ich one?"
    assert state["allowed_stops"] == [*stop_judge.ALLOWED_STOPS, "picking the payment provider"]
    assert command[command.index("--model") + 1] == "claude-sonnet-5-5"
    assert command[command.index("--setting-sources") + 1] == "" and command[command.index("--tools") + 1] == ""
    assert "CLAUDECODE" not in call["env"] and call["timeout"] == stop_judge.TIMEOUT


@pytest.mark.parametrize(
    "out",
    [{"is_error": True, "structured_output": {"waits": 1, "allowed": 0}}, {"result": "no schema"}],
    ids=["error result", "no structured output"],
)
def test_a_call_with_no_verdict_raises(out):
    with pytest.raises(RuntimeError, match="claude -p gave no verdict"):
        stop_judge.judge("Which one?", [], model="claude-haiku-5-5", run=Claude(out))


@pytest.mark.parametrize(
    ("execpath", "runs"),
    [(None, "claude"), ("/nowhere/claude", "claude"), (sys.executable, sys.executable)],
    ids=["unset", "missing file", "executable"],
)
def test_the_judge_runs_the_sessions_own_claude_when_claude_code_names_it(monkeypatch, execpath, runs):
    if execpath is None:
        monkeypatch.delenv("CLAUDE_CODE_EXECPATH", raising=False)
    else:
        monkeypatch.setenv("CLAUDE_CODE_EXECPATH", execpath)
    assert stop_judge.executable() == runs
