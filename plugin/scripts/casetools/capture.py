# ABOUTME: Cuts a case from a landed change: the fix commit, the start commit it landed on, the test files it added or
# ABOUTME: changed (held back from the agent), and the request as the issue stated it. Writes metadata only; runs nothing.
from __future__ import annotations

from pathlib import Path

from casetools.rules import Rules
from casetools.store import Case, RequestSource, git


def test_paths(repo: Path, start: str, fix: str) -> list[str]:
    """Files the change added or modified that are tests by the judging rules at `fix`. Deleted files never count."""
    changed = git(repo, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=AM", start, fix).split("\0")
    rules = Rules.read(repo, fix)
    return sorted(path for path in changed if path and rules.is_test(path))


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
