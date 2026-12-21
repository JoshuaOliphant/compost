# ABOUTME: Admits a case only when its held-back tests discriminate: the fix passes them and the gates, the start
# ABOUTME: fails them; then three grader controls (the fix as a patch, nothing, a tampered test) must score as expected.
from __future__ import annotations

from pathlib import Path

from casetools.judge import ControlBroke, Healthy, Judge, Unhealthy
from casetools.store import Case


def check_health(repo: Path, case: Case) -> Case:
    """`healthy` when the case's held-back tests are what fails its start commit; otherwise `unhealthy` with the
    failing side and the output's tail."""
    match Judge(repo, case).health():
        case Healthy(start_fails):
            return case.move("healthy", "health", start_fails=start_fails)
        case Unhealthy(side, check, tail):
            return case.move("unhealthy", "health", side=side, check=check, tail=tail)


def run_controls(repo: Path, case: Case) -> Case:
    """A control that scores otherwise than expected moves the case to `unhealthy`, naming it; when all hold, the
    state stays and the pass is recorded."""
    found = Judge(repo, case).controls()
    if isinstance(found, ControlBroke):
        return case.move(
            "unhealthy", "controls", control=found.name, expected=found.expected, check=found.check, tail=found.tail
        )
    case.note("controls", passed=list(found.names))
    return case
