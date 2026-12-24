# ABOUTME: What a run was measured with: each case's digest, the scorer digest, the agent settings, the main model its
# ABOUTME: transcripts report and n, plus the plugin's version and commit. Names the parts that differ between two runs.
from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

from casetools.rules import Rules
from casetools.sandbox import fixed_content
from casetools.store import Case, git
from casetools.trial import Session

CASETOOLS = Path(__file__).parent
SCORER_ENTRIES = ("judge.py", "trial.py")
# The plugin this runner ships in: scripts/casetools/instrument.py, two directories below the plugin root.
RUNNER = Path(__file__).resolve().parents[2]

PARTS: dict[str, Callable[[dict], object]] = {
    "case set": lambda found: found.get("cases"),
    "scorer digest": lambda found: found.get("scorer"),
    "n": lambda found: found.get("n"),
    "agent settings": lambda found: found.get("agent"),
    "requested model": lambda found: (found.get("agent") or {}).get("model"),
    "reported model": lambda found: found.get("model"),
}
# Two arms of one results file differ by their agent command on purpose, so the command is not checked between them.
ARM_PARTS = ("case set", "scorer digest", "requested model", "n")
# What two release rows must share to be compared. The plugin and runner commits are recorded and never part of it.
ROW_PARTS = ("case set", "scorer digest", "n", "agent settings", "reported model")
# The parts known before any trial runs: the reported model comes from the transcripts.
PLANNED_PARTS = ("case set", "scorer digest", "n", "agent settings")


def digest(*parts: bytes | str) -> str:
    """One SHA-256 over the parts, each prefixed with its length so no two different lists share a digest."""
    found = hashlib.sha256()
    for part in parts:
        data = part.encode() if isinstance(part, str) else part
        found.update(len(data).to_bytes(8, "big") + data)
    return found.hexdigest()


def case_digest(repo: Path, case: Case) -> str:
    """The case as a trial meets it: its start, its fix, its request and each held-back test file at the fix."""
    files = [part for path in sorted(case.tests) for part in (path, fixed_content(repo, case, path))]
    return digest(case.start, case.fix, case.request, *files)


def scorer_modules() -> list[Path]:
    """The modules that judge and run a trial: judge.py, trial.py and every module of the plugin's own scripts they
    import, directly or through each other, found by reading their imports."""
    found: set[Path] = set()
    pending = [CASETOOLS / name for name in SCORER_ENTRIES]
    while pending:
        module = pending.pop()
        if module in found:
            continue
        found.add(module)
        pending.extend(imported(module))
    return sorted(found)


def imported(module: Path) -> list[Path]:
    """The files of `module`'s imports that live in casetools or beside it in scripts/; any other import is a library."""
    names, siblings = [], []
    for node in ast.walk(ast.parse(module.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module == "casetools":
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("casetools."):
            names.append(node.module.split(".")[1])
        elif isinstance(node, ast.ImportFrom) and node.module:
            siblings.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(alias.name.split(".")[1] for alias in node.names if alias.name.startswith("casetools."))
            siblings.extend(alias.name for alias in node.names)
    beside = [CASETOOLS.parent / f"{name}.py" for name in siblings]
    return [CASETOOLS / f"{name}.py" for name in names] + [file for file in beside if file.is_file()]


def scorer_digest(repo: Path, cases: list[Case]) -> str:
    """Each case's judging commands (setup, gates and the held-back test command, all read at its fix) and the source
    of the modules that judge and run a trial. A change to any of that source starts a new series, even one that
    changes no verdict."""
    commands = []
    for case in sorted(cases, key=lambda found: found.id):
        commands.append([case.id, *Rules.read(repo, case.fix).fingerprint])
    source = [module.read_bytes() for module in scorer_modules()]
    return digest(json.dumps(commands), *source)


def agent_settings(command: list[str], model: str | None, timeout: float) -> dict:
    """The requested model, the trial time limit and the agent command with the plugin path taken out, so the same
    settings on two checkouts of the plugin read as the same."""
    kept = [word for index, word in enumerate(command) if index == 0 or command[index - 1] != "--plugin-dir"]
    return {"model": model, "timeout": timeout, "command": kept}


def reported(sessions: list[Session]) -> dict:
    """The main model and the Claude Code version the sessions report: None when none says, and every distinct value
    when trials disagree, so a run that switched model midway never reads as measured on one."""
    models = sorted({session.model for session in sessions if session.model})
    versions = sorted({session.claude_code for session in sessions if session.claude_code})
    return {"model": ", ".join(models) or None, "claude_code": ", ".join(versions) or None}


def measure(repo: Path, cases: list[Case], n: int, settings: dict) -> dict:
    """The instrument as far as it is known before a trial runs; `reported` fills in the model and Claude Code version
    once there are transcripts."""
    return {
        "cases": {case.id: case_digest(repo, case) for case in cases},
        "scorer": scorer_digest(repo, cases),
        "n": n,
        "agent": settings,
        "model": None,
        "claude_code": None,
    }


def differences(old: dict, new: dict, parts: tuple[str, ...]) -> list[str]:
    """The names of the `parts` on which two instruments differ, in the order given."""
    return [part for part in parts if PARTS[part](old) != PARTS[part](new)]


def head(path: Path | None) -> str | None:
    """The checkout's HEAD commit; None for no path or a directory that is not a checkout."""
    if path is None:
        return None
    found = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return found.stdout.strip() if found.returncode == 0 else None


def version_of(plugin_dir: Path | None) -> dict:
    """The plugin's version from its plugin.json and its checkout's commit; each None when it can't be read."""
    version = None
    if plugin_dir is not None:
        try:
            found = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text())
            version = found.get("version") if isinstance(found, dict) else None
        except (OSError, json.JSONDecodeError):
            pass
    return {"version": version, "commit": head(plugin_dir)}


def dirty(plugin_dir: Path) -> bool:
    """Whether the plugin directory holds uncommitted changes, untracked files included. A directory that is not a
    checkout has no commit to disagree with, so it is never dirty."""
    return head(plugin_dir) is not None and bool(git(plugin_dir, "status", "--porcelain", "--", "."))
