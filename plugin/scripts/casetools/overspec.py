# ABOUTME: The guard against tests that encode the reference fix: one attempt that sees only the request, then each
# ABOUTME: held-back test file scored on its own against it; files it fails are flagged for the user to keep or drop.
from __future__ import annotations

from pathlib import Path

from casetools.health import check_health, run_controls
from casetools.judge import Failed, Judge, OwnWork
from casetools.rules import test_modules
from casetools.store import Case, now
from casetools.trial import TimedOut, Unscorable, run_trial


class RulingError(Exception):
    """A ruling that doesn't fit the case: it isn't in review, or names a test it doesn't hold or leaves one unruled."""


def flag_overspec(
    repo: Path, case: Case, agent_cmd: list[str], timeout: float, transcripts: Path | None = None
) -> Case:
    """Run one request-only attempt and flag each held-back test file it fails, with the failure output. The case goes
    to `review` when anything is flagged, its request came from a PR description, the attempt read the answer, or it
    failed in a way no test file explains (it breaks a gate on its own, or left the clone unscorable); else to
    `admitted`. The attempt's cost is recorded in the case's history."""
    judge = Judge(repo, case)
    trial = run_trial(repo, case, agent_cmd, timeout, transcripts, judge)
    case.note(
        "attempt",
        cost_usd=trial.session.cost_usd,
        seconds=trial.seconds,
        solved=trial.solved,
        reason=trial.reason,
        contaminated=trial.contaminated,
    )
    flagged: list[dict] = []
    unattributed = None
    match trial.outcome:
        case TimedOut():
            flagged = [{"test": test, "output": "the attempt timed out"} for test in test_modules(case)]
        case Unscorable():
            unattributed = trial.reason
        case Failed(kind=OwnWork(inner=inner)):
            unattributed = f"the attempt fails its own gates: {inner.reason}"
            case.note("overspec", unattributed=unattributed)
        case Failed():
            found = judge.attribute(trial.change)
            flagged, unattributed = found.flagged, found.unattributed
            if unattributed:
                case.note("overspec", unattributed=unattributed, tail=found.tail)
    case.flagged = flagged
    to_review = bool(flagged) or case.request_source == "pr-description" or trial.contaminated or bool(unattributed)
    return case.move("review" if to_review else "admitted", "overspec", flagged=[entry["test"] for entry in flagged])


def rule(repo: Path, case: Case, keep: list[str], drop: list[str]) -> Case:
    """Record the user's keep/drop on each flagged test, drop those from the held-back set, and recheck health and the
    controls: a case still healthy is admitted."""
    if case.state != "review":
        raise RulingError(f"{case.id} is {case.state}, not in review")
    unknown = sorted(set(keep + drop) - set(case.tests))
    if unknown:
        raise RulingError(f"{case.id} holds no held-back test {', '.join(unknown)}")
    unruled = sorted({entry["test"] for entry in case.flagged} - set(keep) - set(drop))
    if unruled:
        raise RulingError(f"rule on every flagged test; still unruled: {', '.join(unruled)}")
    case.rulings.append({"at": now(), "keep": keep, "drop": drop})
    case.tests = [path for path in case.tests if path not in drop]
    case.flagged = []
    if check_health(repo, case).state == "healthy" and run_controls(repo, case).state == "healthy":
        case.move("admitted", "ruling", keep=keep, drop=drop)
    return case
