# ABOUTME: Reads and writes what docs/agents/testing.md records about gates: the Gates table with each gate's time and
# ABOUTME: fast or slow mark, and the Limits section. Marks the fast gates, and runs all of them inside one time budget.
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from itertools import dropwhile, takewhile
from pathlib import Path

from casetools.process import clean_env, run_command

TESTING_DOC = "docs/agents/testing.md"
# Seconds the fast gates may take together, both when setup marks them and when a stop runs them.
BUDGET = 120.0
FAST, SLOW = "fast", "slow"
RED_STOP = "Red stop"
# Under the table: the marks the program gave, so a later run can tell the ones the user changed.
MARKED = re.compile(r"^<!-- fast_gates\.py marked (.*) -->$", re.MULTILINE)
TIME_COLUMN, SPEED_COLUMN = "Time", "Speed"
SEPARATOR = re.compile(r"\s*:?-+:?\s*")


@dataclass(frozen=True)
class Row:
    """One gate. `seconds` is None until it was timed, and `speed` is empty until it was marked."""

    name: str
    command: str
    broken: bool = False
    seconds: float | None = None
    speed: str = ""

    @property
    def fast(self) -> bool:
        return self.speed == FAST and not self.broken


@dataclass(frozen=True)
class Failure:
    name: str
    command: str
    output: str


@dataclass(frozen=True)
class Result:
    """One run of the fast gates. `slow` names the gates it left out."""

    ran: list[str] = field(default_factory=list)
    failed: list[Failure] = field(default_factory=list)
    slow: list[str] = field(default_factory=list)
    timed_out: bool = False

    @property
    def failed_names(self) -> list[str]:
        return [failure.name for failure in self.failed]


def unfenced(doc: str) -> str:
    """`doc` with its fenced code blocks taken out, so an example inside one is never read as the doc's own. A fence
    opens with three or more backticks or tildes indented at most three spaces (a backtick fence's info string has no
    backtick, so inline code at a line's start is not one), closes with at least as many of the same, and an unclosed
    one runs to the end, as CommonMark has it."""
    return "".join(line for line, prose in prose_lines(doc) if prose)


def prose_lines(doc: str) -> list[tuple[str, bool]]:
    """Each line with whether it stands outside every fenced code block; a fence's own lines are inside it."""
    found, fence = [], ""
    for line in doc.splitlines(keepends=True):
        opener = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\n"))
        prose = False
        if not fence:
            if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
                fence = opener.group(1)
            else:
                prose = True
        elif (
            opener
            and opener.group(1)[0] == fence[0]
            and len(opener.group(1)) >= len(fence)
            and not opener.group(2).strip()
        ):
            fence = ""
        found.append((line, prose))
    return found


def section(doc: str, heading: str) -> str:
    """The body of the `## <heading>` section of an unfenced Markdown doc, up to the next `## ` heading."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", doc, re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def cells(line: str) -> list[str]:
    """A table line's cells as written, `\\|` left as it is. The outer pipes are not cells."""
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", re.sub(r"(?<!\\)\|$", "", line.strip().removeprefix("|")))]


def parse_row(line: str, columns: list[str]) -> Row | None:
    """The gate a table line records, or None for a line that names no command in backticks. The command is the first
    backtick span of the second cell, and `\\|` in it is a literal pipe."""
    found = [cell.replace("\\|", "|") for cell in cells(line)]
    command = re.search(r"`([^`]+)`", found[1]) if len(found) > 1 else None
    if not command:
        return None

    def column(title: str) -> str:
        index = columns.index(title) if title in columns else len(found)
        return found[index].lower() if index < len(found) else ""

    seconds = re.fullmatch(r"(\d+(?:\.\d+)?) ?s", column(TIME_COLUMN))
    return Row(
        name=found[0],
        command=command.group(1),
        # The Status column is third by position in every doc written before the table had a program reading it.
        broken=len(found) > 2 and found[2].lower().startswith("broken"),
        seconds=float(seconds.group(1)) if seconds else None,
        speed=speed if (speed := column(SPEED_COLUMN)) in (FAST, SLOW) else "",
    )


def table_rows(table: str) -> list[Row]:
    """Each row of the first table that names a command, in order, broken ones included. A second table in the same
    section is about something else, and its backticks are not gates to run."""
    from_table = dropwhile(lambda line: not line.lstrip().startswith("|"), table.splitlines())
    lines = list(takewhile(lambda line: line.lstrip().startswith("|"), from_table))
    columns = cells(lines[0]) if lines else []
    return [row for line in lines if (row := parse_row(line, columns))]


def rows(doc: str) -> list[Row]:
    return table_rows(section(unfenced(doc), "Gates"))


def program_marks(doc: str) -> dict[str, str]:
    """The marks `write` last gave, by gate, from the comment it leaves under the table. {} before it ever ran."""
    found = MARKED.search(section(unfenced(doc), "Gates"))
    try:
        return json.loads(found.group(1)) if found else {}
    except ValueError:
        return {}


def mark(recorded: list[Row], timed: dict[str, float], given: dict[str, str]) -> tuple[list[Row], dict[str, str]]:
    """The rows with the times in `timed` and a mark each, and which marks are the program's. In recorded order, a gate
    is fast when its time fits in what is left of BUDGET, and one that does not fit leaves the rest to the gates after
    it. A gate with no time, or recorded as broken, gets no mark. A mark that `given`, the program's last ones, does not
    hold was made by hand, and stays."""
    left, marked, ours = BUDGET, [], {}
    for row in recorded:
        seconds = timed.get(row.name)
        speed = row.speed
        if not speed or given.get(row.name) == speed:
            speed = "" if seconds is None or row.broken else FAST if seconds <= left else SLOW
            ours |= {row.name: speed} if speed else {}
        marked.append(replace(row, seconds=seconds, speed=speed))
        if marked[-1].fast:
            left -= seconds or 0
    return marked, ours


def write(doc: str, marked: list[Row], ours: dict[str, str]) -> str:
    """`doc` with the Time and Speed cells of its Gates table set from `marked`, both columns added when missing, and a
    comment under it naming the marks in `ours`. No other cell and no other line changes."""
    by_name = {row.name: row for row in marked}
    comment = f"<!-- fast_gates.py marked {json.dumps(ours, ensure_ascii=False)} -->\n"
    written, inside, done, columns = [], False, False, []
    for line, prose in prose_lines(doc):
        if prose and line.startswith("## "):
            inside = line.rstrip() == "## Gates"
        in_table = inside and prose and line.lstrip().startswith("|")
        if columns and not done and not in_table:
            done = True
            written.append(comment)
        if inside and prose and MARKED.match(line):
            continue
        if done or not in_table:
            written.append(line)
            continue
        found = cells(line)
        if not columns:
            columns = found + [title for title in (TIME_COLUMN, SPEED_COLUMN) if title not in found]
            found = columns
        elif all(SEPARATOR.fullmatch(cell) for cell in found):
            written.append(f"|{'|'.join(found + ['---'] * (len(columns) - len(found)))}|\n")
            continue
        else:
            found = found + [""] * (len(columns) - len(found))
            if row := by_name.get(found[0].replace("\\|", "|")):
                found[columns.index(TIME_COLUMN)] = "" if row.seconds is None else f"{row.seconds:g} s"
                found[columns.index(SPEED_COLUMN)] = row.speed
        written.append(f"| {' | '.join(found)} |\n")
    return "".join(written if done else [*written, comment])


def gate_env() -> dict[str, str]:
    """What a gate runs with: the session's environment without uv's own interpreter or the plugin's options, so a
    repo's command never sees the TypeSafe key the Stop hook was started with."""
    return {key: value for key, value in clean_env().items() if not key.startswith("CLAUDE_PLUGIN_")}


def time_gates(recorded: list[Row], cwd: Path, clock: Callable[[], float] = time.monotonic) -> tuple[dict, list]:
    """Runs every gate once, in order: each one's seconds by name, and the ones that failed. A failed gate gets no time,
    since how long it takes to fail says nothing about how long it takes to pass."""
    timed, failed = {}, []
    for row in recorded:
        began = clock()
        passed, output = run_command(row.command, cwd, env=gate_env())
        if passed:
            timed[row.name] = round(clock() - began, 1)
        else:
            failed.append(Failure(row.name, row.command, output))
    return timed, failed


def run_fast(
    recorded: list[Row], cwd: Path, budget: float = BUDGET, clock: Callable[[], float] = time.monotonic
) -> Result:
    """Runs every fast gate in `cwd` and keeps going past a failure, until `budget` seconds are gone."""
    slow = [row.name for row in recorded if not row.fast]
    ran, failed, end = [], [], clock() + budget
    for row in recorded:
        if not row.fast:
            continue
        left = end - clock()
        if left <= 0:
            return Result(ran, failed, slow, timed_out=True)
        passed, output = run_command(row.command, cwd, timeout=left, env=gate_env())
        if not passed and clock() >= end:
            return Result(ran, failed, slow, timed_out=True)
        ran.append(row.name)
        if not passed:
            failed.append(Failure(row.name, row.command, output))
    return Result(ran, failed, slow)


def failure_list(failed: list[Failure]) -> str:
    return "\n".join(f"- {failure.name}: `{failure.command}`" for failure in failed)


def red_stop_on(doc: str) -> bool:
    """Whether the repo turned the red stop on: `Red stop: on` in the doc's Limits section, and nothing else."""
    return limit(doc, RED_STOP) == "on"


def limit(doc: str, name: str) -> str | None:
    """The answer the Limits section records for one limit, None while it is undecided."""
    found = re.search(rf"^{re.escape(name)}:[ \t]*(.*?)[ \t.]*$", section(unfenced(doc), "Limits"), re.MULTILINE)
    return found.group(1) or None if found else None


def set_limit(doc: str, name: str, answer: str) -> str:
    """`doc` with one limit's line in its Limits section written, in place of every line it had there, blank ones too.
    A limit with no line yet goes last in the section, and the section last in the doc."""
    line = f"{name}: {answer}\n"
    lines = prose_lines(doc if doc.endswith("\n") else f"{doc}\n")
    heads = [at for at, (text, prose) in enumerate(lines) if prose and text.startswith("## ")]
    start = next((at for at in heads if lines[at][0].rstrip() == "## Limits"), None)
    if start is None:
        return f"{doc.rstrip()}\n\n## Limits\n\n{line}"
    end = next((at for at in heads if at > start), len(lines))
    section = lines[start + 1 : end]
    old = [at for at, (text, prose) in enumerate(section) if prose and text.startswith(f"{name}:")]
    kept = [text for at, (text, _) in enumerate(section) if at not in old]
    if not old:
        body = "".join(kept).strip("\n")
        kept = ["\n", f"{body}\n" if body else "", *(["\n"] if end < len(lines) else [])]
    kept.insert(old[0] if old else 2, line)
    texts = [text for text, _ in lines]
    return "".join([*texts[: start + 1], *kept, *texts[end:]])
