# ABOUTME: A case's judging rules, read once from docs/agents/testing.md at its fix commit: the Gates table, the `Setup:`
# ABOUTME: step, the `Held-back tests:` command and the test directories, plus which changed files count as tests.
from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from casetools.at_commit import once_at_commit
from casetools.store import Case

TESTING_DOC = "docs/agents/testing.md"
TEST_NAMES = ("test_*", "*_test.*", "*.test.*")
TEST_DIRS = ("tests", "test", "__tests__")
TEST_SUPPORT = ("conftest.py",)
HELD_BACK = re.compile(r"^[-*\s]*Held-back tests?:.*?`([^`]*\{tests\}[^`]*)`", re.MULTILINE)
SETUP = re.compile(r"^[-*\s]*Setup(?: command)?s?:(.*)$", re.MULTILINE)


@dataclass(frozen=True)
class Gate:
    name: str
    command: str


@dataclass(frozen=True)
class Rules:
    setup: tuple[str, ...]
    gates: tuple[Gate, ...]
    held_back: str | None
    test_dirs: tuple[str, ...]

    @classmethod
    def parse(cls, at_commit: str | None, working: str | None) -> Rules:
        """The rules from testing.md as it stood at the fix commit (None: the commit has none) and as it stands in the
        working tree (None: absent). Gates, setup and test directories come from the commit's doc, or the working
        tree's when the commit has no doc. The held-back command comes from the commit's line, else the working tree's,
        since cases captured before the line was added still need it (the fix control proves it runs at that commit)."""
        doc = unfenced(at_commit if at_commit is not None else working or "")
        held_back = HELD_BACK.search(doc) or HELD_BACK.search(unfenced(working or ""))
        setup = SETUP.search(doc)
        return cls(
            setup=tuple(re.findall(r"`([^`]+)`", setup.group(1))) if setup else (),
            gates=tuple(gate_rows(section(doc, "Gates"))),
            held_back=held_back.group(1) if held_back else None,
            test_dirs=tuple(
                span
                for span in re.findall(r"`([^`\s]+/)`", section(doc, "Test convention"))
                if re.search(r"tests?|spec", span)
            ),
        )

    @classmethod
    def read(cls, repo: Path, commit: str) -> Rules:
        """The rules at `commit`. A full sha's testing.md is read from git once per process (OLI-612)."""
        at_commit = once_at_commit(repo, commit, f"show:{TESTING_DOC}", lambda: committed(repo, commit, TESTING_DOC))
        current = repo / TESTING_DOC
        working = current.read_text() if current.is_file() else None
        return cls.parse(at_commit, working)

    def is_test(self, path: str) -> bool:
        """Under a test directory testing.md names, under a `tests/`-like directory, named like a test (`test_*`,
        `*_test.*`, `*.test.*`), or a pytest `conftest.py` anywhere."""
        pure = PurePosixPath(path)
        if any(path.startswith(folder) for folder in self.test_dirs) or any(
            part in TEST_DIRS for part in pure.parts[:-1]
        ):
            return True
        return pure.name in TEST_SUPPORT or any(fnmatch.fnmatch(pure.name, pattern) for pattern in TEST_NAMES)

    @property
    def fingerprint(self) -> list:
        return [
            list(self.setup),
            [[gate.name, gate.command] for gate in self.gates],
            self.held_back,
            list(self.test_dirs),
        ]


def committed(repo: Path, commit: str, path: str) -> str | None:
    """`path` as it stood at `commit`, or None when git can't show it there."""
    shown = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False
    )
    return shown.stdout if shown.returncode == 0 else None


def gate_rows(table: str) -> list[Gate]:
    """Each row of the Gates table that names a command in backticks, in order: the first backtick span is the command.
    A row whose Status reads `broken` is left out: the doc records it fails at the fix commit too, so it would make every
    case unhealthy. `\\|` in a cell is a literal pipe."""
    gates = []
    for line in table.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        command = re.search(r"`([^`]+)`", cells[1]) if len(cells) > 1 else None
        broken = len(cells) > 2 and cells[2].lower().startswith("broken")
        if command and not broken:
            gates.append(Gate(cells[0], command.group(1)))
    return gates


def unfenced(doc: str) -> str:
    """`doc` with its fenced code blocks taken out, so an example inside one is never read as the doc's own. A fence
    opens with three or more backticks or tildes indented at most three spaces (a backtick fence's info string has no
    backtick, so inline code at a line's start is not one), closes with at least as many of the same, and an unclosed
    one runs to the end, as CommonMark has it."""
    kept, fence = [], ""
    for line in doc.splitlines(keepends=True):
        opener = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\n"))
        if not fence:
            if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
                fence = opener.group(1)
            else:
                kept.append(line)
        elif (
            opener
            and opener.group(1)[0] == fence[0]
            and len(opener.group(1)) >= len(fence)
            and not opener.group(2).strip()
        ):
            fence = ""
    return "".join(kept)


def section(doc: str, heading: str) -> str:
    """The body of the `## <heading>` section of an unfenced Markdown doc, up to the next `## ` heading."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", doc, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def test_modules(case: Case) -> list[str]:
    """Held-back files named like tests. The rest (a conftest, a fixture, a helper) support them and are always staged."""
    named = [path for path in case.tests if any(fnmatch.fnmatch(PurePosixPath(path).name, p) for p in TEST_NAMES)]
    return named or list(case.tests)
