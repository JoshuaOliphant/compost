# ABOUTME: One trial: a fresh clone at the case's start, the agent command fed the request on stdin under a time limit,
# ABOUTME: then its changes judged in a fresh clone, the cost from the stream-json result, and a contamination scan.
from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from casetools.judge import NOTHING, Change, Judge, Solved, Verdict
from casetools.process import clean_env, stop
from casetools.sandbox import clone_at
from casetools.store import Case

# What a compost lane worker uses, minus the web: a trial must solve the request from the start commit alone.
TOOLS = "Bash Read Edit Write Glob Grep Skill Agent Task TodoWrite"
DENIED = "WebFetch WebSearch Bash(gh:*) Bash(curl:*) Bash(wget:*)"


@dataclass(frozen=True)
class TimedOut:
    reason = "timeout"


@dataclass(frozen=True)
class Unscorable:
    """The agent left nothing scorable (a git lock, a test path made a directory): its failure, not the case's."""

    detail: str

    @property
    def reason(self) -> str:
        return f"unscorable: {self.detail}"[:300]


@dataclass
class Trial:
    case_id: str
    outcome: Verdict | TimedOut | Unscorable
    cost_usd: float | None
    seconds: float
    contaminated: bool
    transcript: Path | None
    change: Change = NOTHING

    @property
    def solved(self) -> bool:
        return isinstance(self.outcome, Solved)

    @property
    def timed_out(self) -> bool:
        return isinstance(self.outcome, TimedOut)

    @property
    def reason(self) -> str:
        return self.outcome.reason


def default_agent_cmd(plugin_dir: Path | None, model: str | None = None) -> list[str]:
    """Headless Claude Code with stream-json output, the plugin under test, no MCP servers (nothing reaches the
    project's tracker), and no web tools."""
    command = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits"]
    command += ["--allowedTools", TOOLS, "--disallowedTools", DENIED]
    command += ["--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}']
    if plugin_dir:
        command += ["--plugin-dir", str(Path(plugin_dir).expanduser().resolve())]
    if model:
        command += ["--model", model]
    return command


def cost_of(transcript: str) -> float | None:
    """total_cost_usd from the last stream-json `result` line, if the agent printed one."""
    for line in reversed(transcript.splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            cost = event.get("total_cost_usd")
            return float(cost) if isinstance(cost, int | float) else None
    return None


def contaminated(transcript: str, case: Case) -> bool:
    """Whether the transcript names the answer: the fix commit (its 7-character short SHA or more), the pull request
    (`pull/<n>`, `(#<n>)`, `PR #<n>` or `pull request #<n>`, not any `#<n>` in prose), or the branch it landed from
    (8 characters or more; a shorter name such as `fix` would match ordinary words)."""
    needles = [rf"(?<![0-9a-f]){re.escape(case.fix[:7])}"]
    if case.pr:
        needles += [rf"pull/{case.pr}\b", rf"\(#{case.pr}\)", rf"\b(?:PR|pull request) ?#{case.pr}\b"]
    if case.branch and len(case.branch) >= 8:
        needles.append(re.escape(case.branch))
    return re.search("|".join(needles), transcript, re.IGNORECASE) is not None


def run_agent(command: list[str], request: str, cwd: Path, out: Path, timeout: float) -> bool:
    """Run the agent with the request on stdin and its output in `out`; False when it ran out of time and was killed."""
    with out.open("wb") as sink:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=sink,
            stderr=subprocess.STDOUT,
            env=clean_env(),
            start_new_session=True,
        )
        try:
            process.communicate(request.encode(), timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            stop(process)
            return False
        except BaseException:
            stop(process)
            raise


def run_trial(repo: Path, case: Case, agent_cmd: list[str], timeout: float, transcripts: Path | None = None) -> Trial:
    """One attempt at the case from a fresh single-history clone at its start: held-back files are absent (new) or at
    their start version (changed). The transcript is kept under `transcripts` when given; the clone never outlives it."""
    judge = Judge(repo, case)
    with clone_at(repo, case.start) as clone:
        folder = transcripts or clone.parent
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{case.id}-{uuid.uuid4().hex[:8]}.jsonl"
        began = time.monotonic()
        finished = run_agent(agent_cmd, case.request, clone, out, timeout)
        seconds = round(time.monotonic() - began, 1)
        text = out.read_text(errors="replace")
        kept = out if transcripts else None
        common: dict[str, Any] = {
            "cost_usd": cost_of(text),
            "seconds": seconds,
            "contaminated": contaminated(text, case),
        }
        if not finished:
            # Checked first: an agent killed mid-command can leave git state that would make it look unscorable.
            return Trial(case.id, TimedOut(), transcript=kept, **common)
        try:
            change = judge.attempt(clone)
        except (subprocess.CalledProcessError, OSError) as error:
            return Trial(case.id, unscorable(error), transcript=kept, **common)
    # The agent's clone is gone, with anything it left running there; its changes are scored in a fresh one.
    try:
        verdict = judge.verdict(change)
    except (subprocess.CalledProcessError, OSError) as error:
        return Trial(case.id, unscorable(error), transcript=kept, change=change, **common)
    return Trial(case.id, verdict, transcript=kept, change=change, **common)


def unscorable(error: Exception) -> Unscorable:
    detail = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
    return Unscorable(text_of(detail))


def text_of(output: str | bytes | None) -> str:
    return (output.decode(errors="replace") if isinstance(output, bytes) else output or "").strip()
