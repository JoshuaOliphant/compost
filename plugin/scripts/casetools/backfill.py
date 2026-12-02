# ABOUTME: Bootstraps a project's cases from its past merges: lists the changes that landed on the default branch in the
# ABOUTME: window, and checks captured cases as a batch that stops before the next paid attempt would pass the budget.
from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean

from casetools.capture import test_paths
from casetools.health import check_health, run_controls
from casetools.overspec import flag_overspec
from casetools.store import STATES, Case, git, load_cases, load_meta, save_case, store_dir

FIRST_ATTEMPT_ESTIMATE = 4.0
MERGE = re.compile(r"^Merge pull request #(\d+) from [^/\s]+/(\S+)")
SQUASH = re.compile(r"\(#(\d+)\)\s*$")


@dataclass
class Candidate:
    fix: str
    start: str
    pr: int | None
    merged_at: str
    tests: list[str]
    branch: str | None = None
    subject: str = ""


def default_ref(repo: Path) -> str:
    found = subprocess.run(
        ["git", "-C", str(repo), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return found.stdout.strip() if found.returncode == 0 else "HEAD"


def landed(repo: Path, ref: str) -> list[Candidate]:
    """Changes that landed on `ref`'s first-parent line, newest first: merge commits, and single commits whose subject
    ends `(#N)` (a squash merge). Direct commits that name no pull request are not changes to replay; neither git nor
    this can tell a rebase merge's commits from them, so rebase-merged pull requests are not found here."""
    log = git(repo, "log", "--first-parent", "--format=%H%x1f%P%x1f%cI%x1f%B%x1e", ref)
    found = []
    for record in filter(None, (chunk.strip() for chunk in log.split("\x1e"))):
        sha, parents, when, message = record.split("\x1f", 3)
        subject = message.splitlines()[0] if message else ""
        merge, squash = MERGE.match(subject), SQUASH.search(subject)
        if len(parents.split()) > 1:
            pr, branch = (int(merge.group(1)), merge.group(2)) if merge else (None, None)
        elif squash:
            pr, branch = int(squash.group(1)), None
        else:
            continue
        found.append(Candidate(sha, parents.split()[0], pr, when, [], branch, subject))
    return found


def candidates(
    repo: Path, max_merges: int = 50, days: int = 90, ref: str | None = None
) -> tuple[list[Candidate], list[Candidate]]:
    """(kept, skipped): every landed change among the last `max_merges` or within `days`, whichever reaches further;
    kept when it added or changed test files, skipped when it didn't."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    kept, skipped = [], []
    for index, change in enumerate(landed(repo, ref or default_ref(repo))):
        if index >= max_merges and datetime.fromisoformat(change.merged_at) < cutoff:
            break
        change.tests = test_paths(repo, change.start, change.fix)
        (kept if change.tests else skipped).append(change)
    return kept, skipped


def attempt_cost(case: Case) -> float | None:
    """The last request-only attempt's cost; None when there was none or it reported none (killed at the limit)."""
    attempts = [event for event in case.history if event["kind"] == "attempt"]
    cost = attempts[-1]["detail"].get("cost_usd") if attempts else None
    return None if cost is None else float(cost)


def check_case(
    repo: Path, case: Case, agent_cmd: list[str] | None, timeout: float, transcripts: Path | None = None
) -> Case:
    """Health, then the controls, then (with an agent command) the request-only attempt. An admitted case is rechecked
    (health and controls) and stays admitted when both hold, with no new attempt. A git failure on the way, such as a
    fix patch that won't apply, makes the case unhealthy rather than stopping a batch."""
    try:
        admitted = case.state == "admitted"
        if case.state != "healthy":
            check_health(repo, case)
            if case.state == "healthy":
                run_controls(repo, case)
        if admitted and case.state == "healthy":
            case.move("admitted", "recheck")
        elif case.state == "healthy" and agent_cmd:
            flag_overspec(repo, case, agent_cmd, timeout, transcripts)
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or b"").decode(errors="replace") if isinstance(error.stderr, bytes) else error.stderr
        case.move("unhealthy", "error", command=" ".join(map(str, error.cmd))[:300], tail=(detail or "")[-2000:])
    return case


def funnel(store: Path) -> dict:
    """The store's funnel: merges scanned by the last backfill, cases captured, each state's count, the spend the
    attempts reported, and how many attempts reported none (stopped at the time limit), whose spend is not in it."""
    cases = load_cases(store)
    counts = {state: sum(case.state == state for case in cases) for state in STATES if state != "captured"}
    attempted = [case for case in cases if any(event["kind"] == "attempt" for event in case.history)]
    costs = [attempt_cost(case) for case in attempted]
    return {
        "scanned": load_meta(store, "backfill").get("scanned", 0),
        "captured": len(cases),
        "awaiting_check": sum(case.state == "captured" for case in cases),
        **counts,
        "total_spent_usd": round(sum(cost for cost in costs if cost is not None), 4),
        "attempts_cost_unknown": sum(cost is None for cost in costs),
    }


def run_batch(
    repo: Path,
    budget_usd: float,
    agent_cmd: list[str],
    timeout: float,
    transcripts: Path | None = None,
    cap_flag: str | None = None,
) -> dict:
    """Check every captured (or healthy, not yet attempted) case in turn. The budget is an estimated target, not a hard
    ceiling: before each case, stop when the spend so far plus the mean attempt cost so far ($4 before the first) would
    pass it, leaving that case and the rest as they are. An attempt that reported no cost (stopped at the time limit)
    counts at that estimate, never as free. With `cap_flag` (Claude Code's `--max-budget-usd`), each attempt is also
    capped at what is left; that cap is the agent's own estimate and can overshoot, so the result keeps reported and
    estimated spend apart and says by how much the batch went over."""
    store = store_dir(repo)
    spent, costs, stopped = 0.0, [], False
    reported, estimated = 0.0, 0.0
    for case in load_cases(store):
        if case.state not in ("captured", "healthy"):
            continue
        estimate = mean(costs) if costs else FIRST_ATTEMPT_ESTIMATE
        if spent + estimate > budget_usd:
            stopped = True
            break
        command = agent_cmd
        if cap_flag and budget_usd != math.inf:
            command = [*agent_cmd, cap_flag, f"{budget_usd - spent:.2f}"]
        tried = sum(event["kind"] == "attempt" for event in case.history)
        check_case(repo, case, command, timeout, transcripts)
        save_case(store, case)
        if sum(event["kind"] == "attempt" for event in case.history) > tried:
            cost = attempt_cost(case)
            costs.append(estimate if cost is None else cost)
            spent += costs[-1]
            reported += cost or 0.0
            estimated += estimate if cost is None else 0.0
    return {
        **funnel(store),
        "budget": "estimated target" if budget_usd != math.inf else "none",
        "attempt_cap": cap_flag if cap_flag and budget_usd != math.inf else None,
        "reported_usd": round(reported, 4),
        "estimated_usd": round(estimated, 4),
        "spent_usd": round(spent, 4),
        "over_budget_usd": round(max(0.0, spent - budget_usd), 4),
        "stopped_for_budget": stopped,
    }
