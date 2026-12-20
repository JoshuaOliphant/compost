# ABOUTME: Turns trials into a run's report: solved out of N per case, mean cost and time, contaminated and timed-out
# ABOUTME: counts, the solved rate, cost as reported plus unknown, the cases not counted; and the results JSON.
from __future__ import annotations

from statistics import mean

from casetools.store import Case
from casetools.trial import Trial


def summarize(cases: list[Case], trials: list[Trial]) -> dict:
    """Per admitted case with trials, and overall. Contaminated trials stay in the rate and are counted beside it.
    Cost is the sum the trials reported plus a count of trials that reported none, never one figure: a trial stopped
    at its time limit prints no receipt, and leaving it out of a sum would read as money saved."""
    per_case: dict[str, dict] = {}
    for case in cases:
        mine = [trial for trial in trials if trial.case_id == case.id]
        if case.state != "admitted" or not mine:
            continue
        costs = [trial.session.cost_usd for trial in mine if trial.session.cost_usd is not None]
        per_case[case.id] = {
            "solved": sum(trial.solved for trial in mine),
            "n": len(mine),
            "mean_cost_usd": round(mean(costs), 4) if costs else None,
            "mean_seconds": round(mean(trial.seconds for trial in mine), 1),
            "trial_costs_usd": [trial.session.cost_usd for trial in mine],
            "trial_seconds": [trial.seconds for trial in mine],
            "contaminated": sum(trial.contaminated for trial in mine),
            "timeouts": sum(trial.reason == "timeout" for trial in mine),
            "failures": [trial.reason for trial in mine if not trial.solved],
        }
    total = sum(entry["n"] for entry in per_case.values())
    solved = sum(entry["solved"] for entry in per_case.values())
    costs = [cost for entry in per_case.values() for cost in entry["trial_costs_usd"]]
    known = [cost for cost in costs if cost is not None]
    seconds = [spent for entry in per_case.values() for spent in entry["trial_seconds"]]
    return {
        "cases": per_case,
        "solved_rate": round(solved / total, 4) if total else None,
        "trials": total,
        "solved": solved,
        "contaminated": sum(entry["contaminated"] for entry in per_case.values()),
        "timeouts": sum(entry["timeouts"] for entry in per_case.values()),
        "cost_reported_usd": round(sum(known), 4),
        "costs_unknown": len(costs) - len(known),
        "mean_cost_usd": round(mean(known), 4) if known else None,
        "mean_seconds": round(mean(seconds), 1) if seconds else None,
        "not_counted": [{"id": case.id, "state": case.state} for case in cases if case.state != "admitted"],
    }


def metrics(arms: dict[str, dict]) -> dict[str, float | list[float]]:
    """Numbers `prereg.py score` can bar: each arm's solved rate and per-case rates (`<arm>_` prefixed unless the run
    has one unnamed arm), and with two arms the gap each way. An arm that ran no trial has no rate, so a bar on it
    finds its metric missing instead of reading a 0% that nothing measured."""
    found: dict[str, float | list[float]] = {}
    for arm, summary in arms.items():
        if summary["solved_rate"] is None:
            continue
        prefix = f"{arm}_" if arm else ""
        found[f"{prefix}solved_rate"] = summary["solved_rate"]
        found[f"{prefix}case_solved_rates"] = [entry["solved"] / entry["n"] for entry in summary["cases"].values()]
    named = [arm for arm in arms if arm and arms[arm]["solved_rate"] is not None]
    if len(named) == 2:
        first, second = named
        gap = arms[first]["solved_rate"] - arms[second]["solved_rate"]
        found[f"{first}_minus_{second}_solved_rate"] = round(gap, 4)
        found[f"{second}_minus_{first}_solved_rate"] = round(-gap, 4)
    return found


def results(arms: dict[str, dict], ref: str | None, n: int) -> dict:
    return {"ref": ref, "n": n, "metrics": metrics(arms), "arms": arms}


def cost_line(summary: dict) -> str:
    """What the trials reported and how many reported nothing. With no receipt at all it names no dollar amount."""
    known = summary["trials"] - summary["costs_unknown"]
    reported = f"${summary['cost_reported_usd']:.2f} reported" if known else "no cost reported"
    return f"{reported}; {summary['costs_unknown']} cost unknown"


def render(summary: dict) -> str:
    lines = []
    for case_id, entry in summary["cases"].items():
        cost = f"${entry['mean_cost_usd']:.2f}" if entry["mean_cost_usd"] is not None else "cost unknown"
        lines.append(
            f"{case_id}  solved {entry['solved']}/{entry['n']}  mean {cost}, {entry['mean_seconds']:g}s"
            + (f"  contaminated {entry['contaminated']}" if entry["contaminated"] else "")
            + (f"  timeouts {entry['timeouts']}" if entry["timeouts"] else "")
        )
        lines += [f"    unsolved: {reason}" for reason in entry["failures"]]
    rate = summary["solved_rate"]
    lines.append(
        f"solved rate: {'n/a' if rate is None else f'{rate:.0%}'} over {summary['trials']} trials, "
        f"{summary['contaminated']} contaminated, {summary['timeouts']} timed out"
    )
    lines.append(f"total: {summary['solved']}/{summary['trials']} solved; {cost_line(summary)}")
    lines += [f"not counted: {entry['id']} ({entry['state']})" for entry in summary["not_counted"]]
    return "\n".join(lines)
