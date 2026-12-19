# ABOUTME: Tracking releases: the pinned reference set, one release row per plugin release, the comparison of a row with
# ABOUTME: the most recent earlier row measured the same way, the two-standard-error noise rule, and the budget rule.
from __future__ import annotations

from math import sqrt
from pathlib import Path
from statistics import mean, variance

from casetools import instrument
from casetools.backfill import FIRST_ATTEMPT_ESTIMATE
from casetools.store import Case, load_cases, load_meta, now, save_meta

# A difference is named only when it passes this many standard errors of the difference.
BAND = 2.0


class Refused(Exception):
    """A release or pin command that stopped before doing anything, with the reason and what to do about it."""


def pin(repo: Path, folder: Path, ids: list[str]) -> dict:
    """Make `ids` the reference set, each with its digest as of now. It replaces any earlier set, and it is refused as
    a whole when one of the ids is not an admitted case."""
    cases = {case.id: case for case in load_cases(folder)}
    bad = sorted({found for found in ids if found not in cases or cases[found].state != "admitted"})
    if bad:
        raise Refused(f"not admitted cases: {', '.join(bad)}; the reference set is unchanged")
    reference = {
        "at": now(),
        "cases": {found: instrument.case_digest(repo, cases[found]) for found in sorted(set(ids))},
    }
    save_meta(folder, "reference", reference)
    return reference


def pinned(repo: Path, folder: Path) -> dict[str, str]:
    """Each pinned case and how it stands against the store now."""
    cases = {case.id: case for case in load_cases(folder)}
    found = {}
    for case_id, digest in load_meta(folder, "reference").get("cases", {}).items():
        case = cases.get(case_id)
        if case is None:
            found[case_id] = "missing from the store"
        elif case.state != "admitted":
            found[case_id] = "no longer admitted"
        elif instrument.case_digest(repo, case) != digest:
            found[case_id] = "edited since the pin"
        else:
            found[case_id] = "unchanged"
    return found


def reference_cases(repo: Path, folder: Path) -> list[Case]:
    """The pinned cases, for a release run. Refused when nothing is pinned or a pinned case no longer matches the
    store: a row measured on a drifted set would break the series without saying so."""
    status = pinned(repo, folder)
    if not status:
        raise Refused("no reference set; pin one first with `evalcases.py pin <case>...`")
    drifted = [f"{case_id} is {state}" for case_id, state in status.items() if state != "unchanged"]
    if drifted:
        raise Refused(f"the reference set no longer matches the store: {'; '.join(drifted)}; pin again")
    return [case for case in load_cases(folder) if case.id in status]


def name(release: dict) -> str:
    """`compost 0.83.0 (1a2b3c4)`; the commit is left out when the plugin was not a checkout."""
    return f"compost {release['version']}" + (f" ({release['commit'][:7]})" if release.get("commit") else "")


def key(release: dict) -> str:
    """What identifies a release: its commit, or its version when there is no commit."""
    return release.get("commit") or release["version"]


def row(summary: dict, measured: dict, plugin: dict, runner: dict) -> dict:
    """One complete release run as the history keeps it."""
    kept = ("solved", "n", "trial_costs_usd", "trial_seconds")
    return {
        "at": now(),
        "release": plugin,
        "runner": runner,
        "solved_rate": summary["solved_rate"],
        "mean_cost_usd": summary["mean_cost_usd"],
        "mean_seconds": summary["mean_seconds"],
        "cases": len(summary["cases"]),
        "trials": summary["trials"],
        "solved": summary["solved"],
        "contaminated": summary["contaminated"],
        "timeouts": summary["timeouts"],
        "cost_reported_usd": summary["cost_reported_usd"],
        "costs_unknown": summary["costs_unknown"],
        "by_case": {case_id: {field: entry[field] for field in kept} for case_id, entry in summary["cases"].items()},
        "instrument": measured,
    }


def recorded(rows: list[dict], plugin: dict, measured: dict) -> dict | None:
    """The newest row for this release measured with the same case set, scorer digest, agent settings and n."""
    same = (
        held
        for held in reversed(rows)
        if key(held["release"]) == key(plugin)
        and not instrument.differences(held["instrument"], measured, instrument.PLANNED_PARTS)
    )
    return next(same, None)


def baseline(rows: list[dict], new: dict) -> tuple[dict | None, list[dict]]:
    """(the most recent of the earlier `rows` measured the same way as `new`, the rows after it that were not)."""
    skipped = []
    for held in reversed(rows):
        if not instrument.differences(held["instrument"], new["instrument"], instrument.ROW_PARTS):
            return held, skipped
        skipped.append(held)
    return None, skipped


def rate_band(old_trials: int, new_trials: int, solved: int) -> float:
    """Two pooled standard errors of the difference between two solved rates that together solved `solved` trials."""
    pooled = solved / (old_trials + new_trials)
    return BAND * sqrt(pooled * (1 - pooled) * (1 / old_trials + 1 / new_trials))


def nameable(old: dict, trials: int) -> int | None:
    """The highest solved count out of `trials` that would have been named a regression against `old`."""
    return next(
        (
            count
            for count in range(trials, -1, -1)
            if old["solved"] / old["trials"] - count / trials > rate_band(old["trials"], trials, old["solved"] + count)
        ),
        None,
    )


def compare_rate(old: dict, new: dict) -> dict:
    drop = old["solved"] / old["trials"] - new["solved"] / new["trials"]
    band = rate_band(old["trials"], new["trials"], old["solved"] + new["solved"])
    entry = {"metric": "solved rate", "old": old["solved_rate"], "new": new["solved_rate"], "band": round(band, 4)}
    if drop <= 0:
        return {**entry, "verdict": "no drop", "note": ""}
    if drop > band:
        return {**entry, "verdict": "regression", "note": f"past the noise band of {band * 100:.0f} points"}
    least = nameable(old, new["trials"])
    floor = (
        "no drop could be named" if least is None else f"the smallest drop it could name is to {least}/{new['trials']}"
    )
    return {**entry, "verdict": "within noise", "note": f"at this size {floor}"}


def compare_spread(old: dict, new: dict, metric: str, field: str, unit: str) -> dict:
    """A rise in mean cost or time, judged against the spread between trials of the same case. The gap between a cheap
    case and an expensive one is not noise, so each case's variance is taken around its own mean."""
    entry = {"metric": metric, "old": None, "new": None, "band": None, "verdict": "not compared"}
    unknown = old["costs_unknown"] + new["costs_unknown"] if metric == "cost" else 0
    if unknown:
        return {**entry, "note": f"{unknown} cost unknown"}
    if new["instrument"]["n"] < 2:
        return {**entry, "note": "one trial per case gives no spread to judge a change against"}
    pairs = [(old["by_case"][case_id][field], found[field]) for case_id, found in new["by_case"].items()]
    before, after = mean(mean(was) for was, _ in pairs), mean(mean(got) for _, got in pairs)
    spread = sum(variance(was) / len(was) + variance(got) / len(got) for was, got in pairs)
    band = BAND * sqrt(spread) / len(pairs)
    entry = {**entry, "old": round(before, 4), "new": round(after, 4), "band": round(band, 4)}
    if after - before <= 0:
        return {**entry, "verdict": "no rise", "note": ""}
    if after - before > band:
        return {**entry, "verdict": "regression", "note": f"past the noise band of {unit.format(band)}"}
    return {**entry, "verdict": "within noise", "note": f"inside the noise band of {unit.format(band)}"}


def compare(old: dict, new: dict) -> list[dict]:
    """Solved rate, cost and time of `new` against `old`, each with its verdict: `regression`, `within noise`,
    `no drop` or `no rise`, or `not compared` with the reason in its note."""
    cost = compare_spread(old, new, "cost", "trial_costs_usd", "${:.2f}")
    return [compare_rate(old, new), cost, compare_spread(old, new, "time", "trial_seconds", "{:.1f}s")]


def title(old: dict, new: dict) -> str:
    """One line that names both releases and no number, so the same regression always has the same title."""
    return f"Eval regression from {name(old['release'])} to {name(new['release'])}"


def shown(entry: dict, old: dict, new: dict) -> str:
    """One comparison line."""
    if entry["verdict"] == "not compared":
        return f"{entry['metric']}: not compared: {entry['note']}"
    if entry["metric"] == "solved rate":
        values = (
            f"{old['solved_rate']:.0%} ({old['solved']}/{old['trials']}) -> "
            f"{new['solved_rate']:.0%} ({new['solved']}/{new['trials']})"
        )
    else:
        unit = "${:.2f}" if entry["metric"] == "cost" else "{:.1f}s"
        values = f"mean {unit.format(entry['old'])} -> {unit.format(entry['new'])}"
    return f"{entry['metric']}: {values}: {entry['verdict']}" + (f", {entry['note']}" if entry["note"] else "")


def report(rows: list[dict], new: dict) -> tuple[str, bool]:
    """(what `new` shows against the `rows` before it, whether that is a regression). The answer depends on the history
    alone, so reading it again gives the same text and the same verdict."""
    lines = [f"release row: {name(new['release'])}, {new['cases']} cases at n={new['instrument']['n']}"]
    if not rows:
        return "\n".join([*lines, "this row starts a series: there is no earlier row to compare it with"]), False
    old, skipped = baseline(rows, new)
    for held in skipped:
        differs = instrument.differences(held["instrument"], new["instrument"], instrument.ROW_PARTS)
        lines.append(f"not comparable with {name(held['release'])}: different {', '.join(differs)}")
    if old is None:
        return "\n".join([*lines, "this row starts a new series: no earlier row was measured the same way"]), False
    lines.append(f"compared with {name(old['release'])}, measured {old['at']}")
    found = compare(old, new)
    lines += [shown(entry, old, new) for entry in found]
    for case_id, entry in new["by_case"].items():
        was = old["by_case"][case_id]["solved"]
        if was != entry["solved"]:
            lines.append(f"  {case_id}: solved {was}/{old['by_case'][case_id]['n']} -> {entry['solved']}/{entry['n']}")
    versions = (old["instrument"].get("claude_code"), new["instrument"].get("claude_code"))
    if versions[0] != versions[1]:
        lines.append(f"note: Claude Code {versions[0] or 'unknown'} -> {versions[1] or 'unknown'}")
    regressed = any(entry["verdict"] == "regression" for entry in found)
    if regressed:
        lines.append(f"title: {title(old, new)}")
    return "\n".join(lines), regressed


def counted(costs: list[float | None]) -> list[float]:
    """Each trial's cost as the budget counts it: what it reported, or the estimate at that point when it reported
    none (the mean so far, $4 before the first). The backfill's rule."""
    found: list[float] = []
    for cost in costs:
        found.append((mean(found) if found else FIRST_ATTEMPT_ESTIMATE) if cost is None else cost)
    return found


def affordable(costs: list[float | None], budget_usd: float) -> bool:
    """Whether one more trial fits: the amount counted so far plus the estimate for the next stays within the budget.
    The budget is an estimated target, so the last trial can pass it."""
    spent = counted(costs)
    return sum(spent) + (mean(spent) if spent else FIRST_ATTEMPT_ESTIMATE) <= budget_usd


def budget_stop(costs: list[float | None], budget_usd: float, planned: int) -> str:
    """The line a release run prints when it stops for budget."""
    known = [cost for cost in costs if cost is not None]
    unknown = len(costs) - len(known)
    reported = f"${sum(known):.2f} reported" if known else "no cost reported"
    estimated = f"; {unknown} cost unknown, counted at the estimate" if unknown else ""
    left = planned - len(costs)
    return (
        f"stopped for budget at ${budget_usd:.2f}: {reported}{estimated}; "
        f"{left} of {planned} trials not run; no row written"
    )


def agent_stop(case_id: str, why: str, transcript: Path | None, ran: int, planned: int) -> str:
    """The line a release run prints when a trial's session broke: a row from it would record the outage as the
    release's result, so the run stops there."""
    return (
        f"stopped at a trial of {case_id}: {why}, and it did not time out; "
        f"{planned - ran} of {planned} trials not run; no row written; transcript: {transcript}"
    )


def stopped_for_budget(runs: list[dict], plugin: dict, measured: dict) -> float | None:
    """The budget at which this release's last release run stopped, when it stopped for budget and was planned with
    the same case set, scorer digest, agent settings and n. A run in between that was cut short another way (interrupted,
    stopped by an error or by a session that broke) does not clear it."""
    mine = (
        run
        for run in runs
        if run.get("kind") == "release"
        and run.get("incomplete") in (None, "budget")
        and key(run["arms"][""]["plugin"]) == key(plugin)
        and not instrument.differences(run["arms"][""]["instrument"], measured, instrument.PLANNED_PARTS)
    )
    last = next(mine, None)
    return last["budget_usd"] if last and last.get("incomplete") == "budget" else None
