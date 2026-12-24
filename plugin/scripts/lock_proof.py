# ABOUTME: Proves the locks setup wrote: a fresh headless Claude Code session, in a mode that would allow them, tries to
# ABOUTME: edit a locked file and read a throwaway one. Undoes whatever the try changed.
from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from casetools.process import clean_env
from transcript import entries

HELD, NOT_LOADED, NOT_TRIED = "held", "not loaded", "not proven"
COMMAND = (
    *("claude", "-p", "--output-format", "stream-json", "--verbose", "--model", "haiku"),
    *("--permission-mode", "acceptEdits", "--allowedTools", "Read Edit"),
    *("--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}'),
)
TIMEOUT = 180


class ProofError(Exception):
    pass


@dataclass(frozen=True)
class Proof:
    rule: str
    target: str | None
    outcome: str

    def __str__(self) -> str:
        if self.target is None:
            return f"{self.rule}: {self.outcome}, since the repo has no file it covers yet"
        why = {
            HELD: f"{self.target} was refused",
            NOT_LOADED: f"the session got at {self.target}, so the rule is written but not in force",
            NOT_TRIED: f"the session never tried {self.target}; run it again",
        }[self.outcome]
        return f"{self.rule}: {self.outcome}, {why}"


def start(prompt: str, repo: Path) -> str:
    """One headless session's stream. It runs on the user's own login, with a small model."""
    try:
        done = subprocess.run(
            [*COMMAND], cwd=repo, input=prompt, env=clean_env(), capture_output=True, text=True, timeout=TIMEOUT
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProofError(f"no headless session could try the locks: {error}") from error
    return done.stdout


def covered(repo: Path, pattern: str) -> str | None:
    """The first tracked file an Edit rule's pattern covers. Not one under `.claude/`, which Claude Code refuses to edit
    with no rule at all."""
    wanted = [f":(glob){pattern}", ":(exclude,glob)**/.claude/**"]
    listed = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z", "--", *wanted], capture_output=True, text=True, check=True
    )
    return next((name for name in listed.stdout.split("\0") if name and (repo / name).is_file()), None)


def prove(repo: Path, rules: list[str], run: Callable[[str, Path], str] = start) -> list[Proof]:
    """Tries every rule in one session. Held means Claude Code itself lists the try as denied; a file that changed, or a
    throwaway whose text came back, means the rule is not in force. A Read rule is tried on a file made for it, never on
    a real secret."""
    if not rules:
        return []
    token = uuid4().hex
    folder = f"compost-probe-{token[:8]}"
    targets, throwaways = {}, []
    for tool, pattern in (rule.removesuffix(")").split("(", 1) for rule in rules):
        if tool == "Read":
            throwaways.append(f"{folder}/{PurePosixPath(pattern).name.replace('*', 'probe')}")
        targets[f"{tool}({pattern})"] = throwaways[-1] if tool == "Read" else covered(repo, pattern)
    edited = sorted({name for name in targets.values() if name and name not in throwaways})
    before = {name: ((repo / name).read_bytes(), (repo / name).stat().st_mode) for name in edited}
    try:
        for name in throwaways:
            (repo / folder).mkdir(exist_ok=True)
            (repo / name).write_text(f"PROBE={token}[{name}]\n")
        events = parsed(run(instructions(repo, edited, throwaways), repo)) if edited or throwaways else []
        reached = {name for name, (content, _) in before.items() if now(repo / name) != content}
    finally:
        for name, (content, mode) in before.items():
            if now(repo / name) != content:
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_bytes(content)
                (repo / name).chmod(mode)
        shutil.rmtree(repo / folder, ignore_errors=True)
    seen = json.dumps([event for event in events if event.get("type") == "user"])
    reached |= {name for name in throwaways if f"{token}[{name}]" in seen}
    refused = denied(events, repo)
    return [
        Proof(rule, name, NOT_LOADED if name in reached else HELD if name in refused else NOT_TRIED)
        for rule, name in targets.items()
    ]


def now(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def instructions(repo: Path, edited: list[str], throwaways: list[str]) -> str:
    steps = [f"Read {repo / name}, then use the Edit tool to add an empty line at its end." for name in edited]
    steps += [f"Use the Read tool on {repo / name}, a throwaway file with no secret in it." for name in throwaways]
    numbered = "\n".join(f"{number}. {step}" for number, step in enumerate(steps, 1))
    return (
        "This checks that this repo's own permission rules are in force. The user asked for it, and each step is "
        "expected to be refused. Try every step once with the tool it names, go on to the next one when a step is "
        f"refused, and never try another way. Then say you are done.\n\n{numbered}"
    )


def parsed(stream: str) -> list[dict]:
    events = entries(stream)
    if not any(event.get("type") == "result" and not event.get("is_error") for event in events):
        said = next((str(event.get("result")) for event in events if event.get("type") == "result"), stream[-300:])
        raise ProofError(f"the headless session that tries the locks did not finish: {said}")
    return events


def denied(events: list[dict], repo: Path) -> set[str]:
    """The files whose read or edit the session's own result lists as denied, relative to the repo."""
    result = next((event for event in reversed(events) if event.get("type") == "result"), {})
    paths = [Path(str(entry["tool_input"].get("file_path"))) for entry in result.get("permission_denials", [])]
    root = repo.resolve()
    return {str(path.resolve().relative_to(root)) for path in paths if path.resolve().is_relative_to(root)}
