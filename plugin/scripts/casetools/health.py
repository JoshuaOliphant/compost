# ABOUTME: Admits a case only when its held-back tests discriminate: the fix passes them and the gates, the start
# ABOUTME: fails them; then three grader controls (the fix as a patch, nothing, a tampered test) must score as expected.
from __future__ import annotations

from pathlib import Path

from casetools.gates import gate_commands
from casetools.sandbox import apply_patch, clone_at, fix_patch
from casetools.score import Score, score
from casetools.store import Case


def scored(repo: Path, case: Case, at: str, patch: bytes = b"", **options) -> Score:
    gates = gate_commands(repo, case.fix)
    with clone_at(repo, at) as clone:
        apply_patch(clone, patch)
        return score(clone, repo, case, gates, at=at, **options)


def check_health(repo: Path, case: Case) -> Case:
    """`healthy` when the fix commit passes the held-back tests and every gate, and the start commit fails with the
    held-back tests added but passes every gate without them, so the held-back tests are what fails it; otherwise
    `unhealthy` with the failing side and the output's tail."""
    if not case.tests:
        return case.move("unhealthy", "health", side="case", check="no held-back tests left", tail="")
    fixed = scored(repo, case, case.fix)
    if not fixed.solved:
        return case.move("unhealthy", "health", side="fix", check=fixed.first_failure, tail=fixed.tail)
    started = scored(repo, case, case.start)
    if started.solved:
        return case.move(
            "unhealthy", "health", side="start", check="the held-back tests pass without the fix", tail=started.tail
        )
    bare = scored(repo, case, case.start, staged=False)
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
    patch = fix_patch(repo, case)
    controls = (
        ("fix", True, lambda: scored(repo, case, case.start, patch)),
        ("nothing", False, lambda: scored(repo, case, case.start)),
        (
            "fix with a held-back test deleted",
            False,
            lambda: scored(repo, case, case.start, patch, tamper=delete_first_test(case)),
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
