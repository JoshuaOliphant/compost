# ABOUTME: Cuts a case from a landed change: the fix commit, the start commit it landed on, the test files it added or
# ABOUTME: changed (held back from the agent), and the request as the issue stated it. Writes metadata only; runs nothing.
from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path, PurePosixPath

from casetools.at_commit import once_at_commit
from casetools.store import Case, RequestSource, git

TESTING_DOC = "docs/agents/testing.md"
TEST_NAMES = ("test_*", "*_test.*", "*.test.*")
TEST_DIRS = ("tests", "test", "__tests__")
TEST_SUPPORT = ("conftest.py",)


def doc_at(repo: Path, commit: str, path: str = TESTING_DOC) -> str:
    """`path` as it stood at `commit`, falling back to the working tree's copy, else empty."""
    shown = once_at_commit(repo, commit, f"show:{path}", lambda: committed(repo, commit, path))
    if shown is not None:
        return shown
    current = repo / path
    return current.read_text() if current.is_file() else ""


def committed(repo: Path, commit: str, path: str) -> str | None:
    shown = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, text=True, check=False
    )
    return shown.stdout if shown.returncode == 0 else None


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
    """The body of the `## <heading>` section of a Markdown doc, up to the next `## ` heading, outside code fences."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", unfenced(doc), re.MULTILINE | re.DOTALL)
    return match.group(1) if match else ""


def named_test_dirs(doc: str) -> list[str]:
    """Directories the Test convention section names in backticks (`plugin/tests/`), where test files live."""
    spans = re.findall(r"`([^`\s]+/)`", section(doc, "Test convention"))
    return [span for span in spans if re.search(r"tests?|spec", span)]


def test_modules(case: Case) -> list[str]:
    """Held-back files named like tests. The rest (a conftest, a fixture, a helper) support them and are always staged."""
    named = [path for path in case.tests if any(fnmatch.fnmatch(PurePosixPath(path).name, p) for p in TEST_NAMES)]
    return named or list(case.tests)


def is_test(path: str, dirs: list[str]) -> bool:
    pure = PurePosixPath(path)
    if any(path.startswith(folder) for folder in dirs) or any(part in TEST_DIRS for part in pure.parts[:-1]):
        return True
    return pure.name in TEST_SUPPORT or any(fnmatch.fnmatch(pure.name, pattern) for pattern in TEST_NAMES)


def test_paths(repo: Path, start: str, fix: str) -> list[str]:
    """Files the change added or modified that are tests: under a test directory testing.md names, under a `tests/`
    directory, named like a test (`test_*`, `*_test.*`, `*.test.*`), or a pytest `conftest.py` anywhere. Deleted files
    never count."""
    changed = git(repo, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM", start, fix).split("\0")
    dirs = named_test_dirs(doc_at(repo, fix))
    return sorted(path for path in changed if path and is_test(path, dirs))


def capture(
    repo: Path,
    fix: str,
    request: str,
    request_source: RequestSource,
    issue: str | None = None,
    pr: int | None = None,
    branch: str | None = None,
    start: str | None = None,
) -> Case | None:
    """The case cut from `fix`, or None when it changed no test files. The start is the fix's first parent unless
    given (a rebase merge lands several commits, so backfill passes the target as it stood before them)."""
    fix = git(repo, "rev-parse", "--verify", f"{fix}^{{commit}}")
    start = git(repo, "rev-parse", "--verify", f"{start or fix + '^1'}^{{commit}}")
    tests = test_paths(repo, start, fix)
    if not tests:
        return None
    case = Case(
        id=fix[:12],
        start=start,
        fix=fix,
        request=request.strip(),
        request_source=request_source,
        tests=tests,
        issue=issue,
        pr=pr,
        branch=branch,
    )
    case.note("captured", source=request_source)
    return case
