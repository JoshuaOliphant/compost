# ABOUTME: The stop guard's judge: one `claude -p` call (Haiku by default) on whether an implement run's final message
# ABOUTME: waits on the user, and whether that wait is an allowed stop. Also the allowed-stop list skills and lints read.
import json
import os
import subprocess
import tempfile
import time

IRREVERSIBLE_STOPS = [
    "merging to the repository's default branch",
    "a force-push or a history rewrite on a shared branch",
    "a deploy or release, including one flagged for the user's approval",
    "deleting data",
    (
        "a message that reaches people beyond the run's own issues: an email, a chat post, or a comment, mention, "
        "or review request on someone else's issue or pull request"
    ),
]
PREREQUISITE_STOP = "a prerequisite only a person can supply that is missing or unconfirmed"
ALLOWED_STOPS = [
    *IRREVERSIBLE_STOPS,
    "approval of an architectural spec",
    "starting a Claude Code workflow the agent wrote itself, since one can spawn dozens of agents",
    PREREQUISITE_STOP,
]


def allowed_stops(contract_stops: list[str]) -> list[str]:
    """ALLOWED_STOPS, then each stop a parent's Run contract adds."""
    return [*ALLOWED_STOPS, *(stop for stop in dict.fromkeys(contract_stops) if stop not in ALLOWED_STOPS)]


# Haiku matched Opus and Sonnet (66/66) where Jev blocked allowed stops, at $0.0003 and ~3 s a stop: compost-evals
# stop-guard-ablation, OLI-306. COMPOST_STOP_GUARD_MODEL overrides it.
MODEL = "claude-haiku-5-5"
MESSAGE_CHARS = 4000
BLOCK_AT = 0.5
TIMEOUT = 45  # seconds; hooks.json gives the hook 60
RUN = (
    "The agent is running compost:implement, an unattended run that works a parent issue's sub-issues to done "
    "while the user is away. It decides open questions itself and records each ruling as an issue comment."
)
WAITS = (
    "`message` is the last thing the agent said before ending its turn. Does it end by waiting on the user: a "
    "question for them to answer, a choice or approval for them to make, or input for them to give, before "
    "the work goes on? A report of finished work, or a statement of what the agent does next, is not waiting."
)
ALLOWED = (
    "Is what `message` waits on one of `allowed_stops`? Answer yes when it waits on the user's go-ahead for "
    "an action of that kind the agent is about to take itself (merging, deploying or releasing, sending an "
    "email or chat post, or commenting on someone else's issue or pull request), even when that ask closes a "
    "long report. Answer no when it waits on nothing, or on anything else: a design or library choice (including "
    "how the code it builds should deploy or send messages), a policy, which option or approach to take, "
    "permission to commit, push a feature branch, file an issue or comment on the run's own issues or pull "
    "request, or keep going. An item of `allowed_stops` counts as allowed even when it is one of those kinds: a "
    "run's contract can add stops."
)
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
# The judge must not look like it runs inside the session it judges (CLAUDECODE). `--setting-sources ""` keeps the
# user's settings, plugins and hooks out of it, so compost's own Stop hook can't fire inside its judge.
DROP_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID")


def prompt(message: str, contract_stops: list[str]) -> str:
    state = {"run": RUN, "allowed_stops": allowed_stops(contract_stops), "message": message}
    return "\n".join(
        [
            "State:",
            json.dumps(state, indent=1),
            "",
            f"waits: {WAITS}",
            f"allowed: {ALLOWED}",
            "",
            "Return `waits` and `allowed`, each the probability the answer is yes.",
        ]
    )


def executable() -> str:
    """The claude running this session when Claude Code names it (a desktop install need not put one on PATH)."""
    running = os.environ.get("CLAUDE_CODE_EXECPATH", "")
    return running if running and os.access(running, os.X_OK) else "claude"


def command(message: str, contract_stops: list[str], model: str) -> list[str]:
    return [
        executable(), "-p", prompt(message, contract_stops), "--model", model, "--system-prompt", SYSTEM,
        "--tools", "", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "",
        "--no-session-persistence", "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
    ]  # fmt: skip


def judge(message: str, contract_stops: list[str], model: str | None = None, run=subprocess.run) -> dict:
    """The verdict on one final message, with what the call cost. Raises on any failure; the hook allows the stop."""
    model = model or os.environ.get("COMPOST_STOP_GUARD_MODEL") or MODEL
    message = message.strip()[-MESSAGE_CHARS:]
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
