# ABOUTME: Reads a project's gates from the Gates table of docs/agents/testing.md at a commit (the working tree's copy
# ABOUTME: when the commit has none), its `Setup:` step for a fresh clone, and its `Held-back tests:` command. Never copies.
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from casetools.capture import TESTING_DOC, doc_at, section, unfenced


@dataclass(frozen=True)
class Gate:
    name: str
    command: str


def gate_commands(repo: Path, commit: str) -> list[Gate]:
    """Each row of the Gates table that names a command in backticks, in order: the first backtick span is the command.
    A row whose Status reads `broken` is left out: the doc records it fails at the fix commit too, so it would make every
    case unhealthy. `\\|` in a cell is a literal pipe."""
    gates = []
    for line in section(doc_at(repo, commit), "Gates").splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        command = re.search(r"`([^`]+)`", cells[1]) if len(cells) > 1 else None
        broken = len(cells) > 2 and cells[2].lower().startswith("broken")
        if command and not broken:
            gates.append(Gate(cells[0], command.group(1)))
    return gates


def setup_commands(repo: Path, commit: str) -> list[str]:
    """The commands on testing.md's `Setup:` line (dependencies a fresh clone needs before its gates), in order;
    none when the line is missing or names no command in backticks."""
    found = re.search(r"^[-*\s]*Setup(?: command)?s?:(.*)$", unfenced(doc_at(repo, commit)), re.MULTILINE)
    return re.findall(r"`([^`]+)`", found.group(1)) if found else []


HELD_BACK = re.compile(r"^[-*\s]*Held-back tests?:.*?`([^`]*\{tests\}[^`]*)`", re.MULTILINE)


def held_back_command(repo: Path, commit: str) -> str | None:
    """The command on testing.md's `Held-back tests:` line, which runs just the test files put in place of `{tests}`
    (for example `uv run pytest --no-cov {tests}`): the commit's, else the working tree's, since cases captured before
    the line was added still need it (the fix control proves it runs at that commit). None when neither has one."""
    current = repo / TESTING_DOC
    for doc in (doc_at(repo, commit), current.read_text() if current.is_file() else ""):
        found = HELD_BACK.search(unfenced(doc))
        if found:
            return found.group(1)
    return None
