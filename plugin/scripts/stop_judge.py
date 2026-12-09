# ABOUTME: Judges an implement run's final message for the stop guard with one `claude -p` call: does it wait on the
# ABOUTME: user, and is that wait one of the allowed stops. Same question and threshold the Jev stop-guard tool used.
import json
import os
import subprocess
import tempfile
import time

from jevtools import meta

MODEL = "claude-opus-5-5"
BLOCK_AT = meta.BLOCK_AT
TIMEOUT = 45  # seconds; the hook's own timeout in hooks.json is above this
SYSTEM = (
    "You judge one message for compost's stop guard. Answer both questions from the state alone, as probabilities "
    "that reflect your real confidence."
)
SCHEMA = {
    "type": "object",
    "required": ["waits", "allowed"],
    "properties": {
        "waits": {"type": "number", "minimum": 0, "maximum": 1},
        "allowed": {"type": "number", "minimum": 0, "maximum": 1},
    },
}
# A nested claude must not think it runs inside this session (CLAUDECODE), nor load the user's settings, plugins
# and hooks: `--setting-sources ""` keeps compost's own Stop hook from firing inside its judge.
DROP_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID")


def prompt(message: str, contract_stops: list[str]) -> str:
    state = {"run": meta.RUN, "allowed_stops": meta.allowed_stops(contract_stops), "message": message}
    return "\n".join(
        [
            "State:",
            json.dumps(state, indent=1),
            "",
            f"waits: {meta.MESSAGE_WAITS.instructions}",
            f"allowed: {meta.MESSAGE_ALLOWED.instructions}",
            "",
            "Return `waits` and `allowed`, each the probability the answer is yes.",
        ]
    )


def command(message: str, contract_stops: list[str], model: str) -> list[str]:
    return [
        "claude", "-p", prompt(message, contract_stops), "--model", model, "--system-prompt", SYSTEM,
        "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
        "--no-session-persistence", "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
    ]  # fmt: skip


def judge(message: str, contract_stops: list[str], model: str | None = None, run=subprocess.run) -> dict:
    """The verdict on one final message, with what the call cost. Raises on any failure; the hook allows the stop."""
    model = model or os.environ.get("COMPOST_STOP_GUARD_MODEL") or MODEL
    message = message.strip()[-meta.MESSAGE_CHARS :]
    env = {key: value for key, value in os.environ.items() if key not in DROP_ENV}
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as cwd:
        done = run(
            command(message, contract_stops, model), cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT
        )
    out = json.loads(done.stdout)
    if out.get("is_error") or not isinstance(out.get("structured_output"), dict):
        raise RuntimeError(f"claude -p gave no verdict: {str(out)[:300]}")
    answer = out["structured_output"]
    waits, allowed = (min(max(float(answer[key]), 0.0), 1.0) for key in ("waits", "allowed"))
    score = waits * (1 - allowed)
    return {
        "block": score >= BLOCK_AT,
        "score": round(score, 3),
        "waits": round(waits, 3),
        "allowed": round(allowed, 3),
        "model": model,
        "seconds": round(time.monotonic() - start, 2),
        "cost_usd": out.get("total_cost_usd", 0),
    }
