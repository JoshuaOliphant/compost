# ABOUTME: Admits a case only when its held-back tests discriminate: the fix passes them and the gates, the start
# ABOUTME: fails them; then three grader controls (the fix as a patch, nothing, a tampered test) must score as expected.
from __future__ import annotations

from pathlib import Path

from casetools.rules import Rules
from casetools.sandbox import apply_patch, clone_at, fix_patch
from casetools.score import Score, score
from casetools.store import Case


def scored(repo: Path, case: Case, rules: Rules, at: str, patch: bytes = b"", **options) -> Score:
    with clone_at(repo, at) as clone:
        apply_patch(clone, patch)
        return score(clone, repo, case, rules, **options)


OWN_WORK = "own work: "


def judged(repo: Path, case: Case, full: bytes, code: bytes, **options) -> Score:
    """Score a change from the start: `full` is all of it, `code` the same without test files. Without a held-back test
    command, `code` with the held-back tests in place must pass every gate. With one (a repo whose coverage gate needs
    the change's own tests), `full` must pass every gate as it stands, then `code` must pass the held-back tests run by
    that command, so tests the change wrote count toward its gates but never toward the held-back check."""
    rules = Rules.read(repo, case.fix)
    if rules.held_back is None:
        return scored(repo, case, rules, case.start, code, **options)
    own = scored(repo, case, rules, case.start, full, staged=False)
    if not own.solved:
        return Score(False, f"{OWN_WORK}{own.first_failure}", own.tail)
    return scored(repo, case, rules, case.start, code, command=rules.held_back, **options)


def check_health(repo: Path, case: Case) -> Case:
    """`healthy` when the fix commit passes the held-back tests and every gate, and the start commit fails with the
    held-back tests added but passes every gate without them, so the held-back tests are what fails it; otherwise
    `unhealthy` with the failing side and the output's tail."""
    if not case.tests:
        return case.move("unhealthy", "health", side="case", check="no held-back tests left", tail="")
    rules = Rules.read(repo, case.fix)
    fixed = scored(repo, case, rules, case.fix)
    if not fixed.solved:
        return case.move("unhealthy", "health", side="fix", check=fixed.first_failure, tail=fixed.tail)
    started = scored(repo, case, rules, case.start, command=rules.held_back)
    if started.solved:
        return case.move(
            "unhealthy", "health", side="start", check="the held-back tests pass without the fix", tail=started.tail
        )
    bare = scored(repo, case, rules, case.start, staged=False)
    if not bare.solved:
        return case.move(
            "unhealthy",
            "health",
            side="start",
            check=f"the start fails without the held-back tests: {bare.first_failure}",
            tail=bare.tail,
        )
    return case.move("healthy", "health", start_fails=started.first_failure)


def delete_first_test(case: Case):
    def tamper(clone: Path) -> None:
        (clone / case.tests[0]).unlink(missing_ok=True)

    return tamper


def run_controls(repo: Path, case: Case) -> Case:
    """The grader's controls, each from the start commit: the fix applied as a patch scores solved, nothing applied
    scores unsolved, and the fix with a held-back test deleted after setup scores unsolved. A control that scores
    otherwise moves the case to `unhealthy`, naming it; when all hold, the state stays and the pass is recorded."""
    patch, full = fix_patch(repo, case), fix_patch(repo, case, tests=True)
    controls = (
        ("fix", True, lambda: judged(repo, case, full, patch)),
        ("nothing", False, lambda: judged(repo, case, b"", b"")),
        (
            "fix with a held-back test deleted",
            False,
            lambda: judged(repo, case, full, patch, tamper=delete_first_test(case)),
        ),
    )
    for name, expected, run in controls:
        result = run()
        if result.solved != expected:
            want = "solved" if expected else "unsolved"
            return case.move(
                "unhealthy", "controls", control=name, expected=want, check=result.first_failure, tail=result.tail
            )
    case.note("controls", passed=[name for name, _, _ in controls])
    return case
