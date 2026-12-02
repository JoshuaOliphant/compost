# ABOUTME: Reads a project's gates from the Gates table of docs/agents/testing.md at a commit (the working tree's copy
# ABOUTME: when the commit has none), and its setup step for a fresh clone from that doc's `Setup:` line. Never copies them.
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from casetools.capture import doc_at, section


@dataclass(frozen=True)
class Gate:
    name: str
    command: str


def gate_commands(repo: Path, commit: str) -> list[Gate]:
    """Each row of the Gates table that names a command in backticks, in order: the first backtick span is the command."""
    gates = []
    for line in section(doc_at(repo, commit), "Gates").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.lstrip().startswith("|"):
            continue
        command = re.search(r"`([^`]+)`", cells[1])
        if command:
            gates.append(Gate(cells[0], command.group(1)))
    return gates


def setup_commands(repo: Path, commit: str) -> list[str]:
    """The commands on testing.md's `Setup:` line (dependencies a fresh clone needs before its gates), in order;
    none when the line is missing or names no command in backticks."""
    found = re.search(r"^[-*\s]*Setup(?: command)?s?:(.*)$", doc_at(repo, commit), re.MULTILINE)
    return re.findall(r"`([^`]+)`", found.group(1)) if found else []
