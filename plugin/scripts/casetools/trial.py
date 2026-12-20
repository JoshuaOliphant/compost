# ABOUTME: One trial: a fresh clone at the case's start, the agent command fed the request on stdin under a time limit,
# ABOUTME: then the scorer with the held-back tests restored, the transcript's session, and a contamination scan.
from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from casetools.capture import doc_at, is_test, named_test_dirs
from casetools.health import judged
from casetools.sandbox import clone_at
from casetools.score import clean_env, stop
from casetools.store import Case, git

# What a compost lane worker uses, minus the web: a trial must solve the request from the start commit alone.
TOOLS = "Bash Read Edit Write Glob Grep Skill Agent Task TodoWrite"
DENIED = "WebFetch WebSearch Bash(gh:*) Bash(curl:*) Bash(wget:*)"


@dataclass(frozen=True)
class Session:
    """What the agent's stream-json transcript reports: the cost on its last `result` line, the model and Claude Code
    version on its first `system` line that names a model, and how it ended: `clean`, `error` when that last result
    says the session ended in an error, or `no result` when it printed none (it died, never started, or was killed)."""

    cost_usd: float | None
    model: str | None
    claude_code: str | None
    ended: Literal["clean", "error", "no result"]


@dataclass
class Trial:
    case_id: str
    solved: bool
    reason: str
    session: Session
    seconds: float
    contaminated: bool
    transcript: Path | None
    patch: bytes = b""

    @property
    def cost_usd(self) -> float | None:
        return self.session.cost_usd

    @property
    def broke(self) -> str | None:
        """Why this trial measured an outage and not the plugin; None for a session that ran to an end of its own,
        whatever it solved, and for a trial stopped at its time limit, which printed no result because it was killed."""
        if self.reason == "timeout" or self.session.ended == "clean":
            return None
        if self.session.ended == "error":
            return "the agent's session ended in an error"
        return "the agent printed no result line"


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


def read_session(transcript: str) -> Session:
    """The session a stream-json transcript reports. A line that is not a JSON object is skipped, whatever makes it
    unreadable."""
    events = []
    for line in transcript.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(event, dict):
            events.append(event)
    init = next(
        (event for event in events if event.get("type") == "system" and isinstance(event.get("model"), str)), {}
    )
    results = [event for event in events if event.get("type") == "result"]
    last = results[-1] if results else {}
    cost = last.get("total_cost_usd")
    version = init.get("claude_code_version")
    ended: Literal["clean", "error", "no result"] = "no result"
    if results:
        ended = "error" if last.get("is_error") is True else "clean"
    return Session(
        cost_usd=float(cost) if isinstance(cost, int | float) else None,
        model=init.get("model"),
        claude_code=str(version) if version else None,
        ended=ended,
    )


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


def attempt_patch(clone: Path, repo: Path, case: Case, tests: bool = False) -> bytes:
    """What the agent changed since the start, committed or not, as a binary patch, leaving out every test file it
    added, changed or deleted (`capture.is_test`) unless `tests`: the held-back check rests on the held-back tests
    and the start's own, never on tests the attempt wrote or edited."""
    git(clone, "add", "-A")
    dirs = named_test_dirs(doc_at(repo, case.fix))
    names = git(clone, "diff", "--cached", "--name-only", "-z", "--no-renames", case.start).split("\0")
    excluded = [] if tests else [path for path in names if path and is_test(path, dirs)]
    tests_out = [f":(top,literal,exclude){path}" for path in excluded]
    return subprocess.run(
        ["git", "-C", str(clone), "diff", "--cached", "--binary", "--no-renames", "--no-ext-diff", "--no-textconv"]
        + [case.start, "--", ":/", *tests_out],
        check=True,
        capture_output=True,
    ).stdout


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
            "session": read_session(text),
            "seconds": seconds,
            "contaminated": contaminated(text, case),
        }
        if not finished:
            # Checked first: an agent killed mid-command can leave git state that would make it look unscorable.
            return Trial(case.id, False, "timeout", transcript=kept, **common)
        try:
            full, patch = attempt_patch(clone, repo, case, tests=True), attempt_patch(clone, repo, case)
        except (subprocess.CalledProcessError, OSError) as error:
            return unscorable(case, error, kept, common)
    # The agent's clone is gone, with anything it left running there; its changes are scored in a fresh one.
    try:
        result = judged(repo, case, full, patch)
    except (subprocess.CalledProcessError, OSError) as error:
        return unscorable(case, error, kept, common)
    return Trial(case.id, result.solved, result.first_failure or "solved", transcript=kept, patch=patch, **common)


def unscorable(case: Case, error: Exception, kept: Path | None, common: dict[str, Any]) -> Trial:
    """The agent left nothing scorable (a git lock, a test path made a directory): its failure, not the case's."""
    detail = error.stderr if isinstance(error, subprocess.CalledProcessError) else str(error)
    return Trial(case.id, False, f"unscorable: {text_of(detail)}"[:300], transcript=kept, **common)


def text_of(output: str | bytes | None) -> str:
    return (output.decode(errors="replace") if isinstance(output, bytes) else output or "").strip()
