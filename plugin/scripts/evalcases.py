#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: A project's own eval cases, cut from its merged changes and kept outside the repo: capture, check, review, run
# ABOUTME: against a compost version, backfill, funnel, summary, and the pinned reference set with its row per release.
from __future__ import annotations

import argparse
import json
import math
import shlex
import signal
import subprocess
import sys
from pathlib import Path
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from casetools import backfill, instrument, release, report, store
from casetools.capture import capture
from casetools.overspec import RulingError, rule
from casetools.trial import Trial, default_agent_cmd, run_trial

OK, STORE_ERROR, NO_TESTS = 0, 2, 3
# A release run's own exits: its row regressed against the row before it, or it stopped before it could write a row.
REGRESSION, INCOMPLETE = 4, 5
INTERRUPTED = 130


def agent_command(args: argparse.Namespace) -> list[str]:
    return shlex.split(args.agent_cmd) if args.agent_cmd else default_agent_cmd(args.plugin_dir, args.model)


def where(args: argparse.Namespace, out: TextIO) -> int:
    if args.set is not None:
        store.record_store(args.repo, Path(args.set) if args.set else store.store_dir(args.repo))
    recorded = "recorded" if store.recorded(args.repo) else "default, not yet recorded"
    print(f"{store.store_dir(args.repo)} ({recorded}; key {store.repo_key(args.repo)})", file=out)
    return OK


def capture_command(args: argparse.Namespace, out: TextIO) -> int:
    request = Path(args.request_file).read_text()
    case = capture(args.repo, args.fix, request, args.source, args.issue, args.pr, args.branch, args.start)
    if case is None:
        print(f"no case: {args.fix} added or changed no test files", file=out)
        return NO_TESTS
    if not store.recorded(args.repo):
        store.record_store(args.repo, store.store_dir(args.repo))
    folder = store.store_dir(args.repo)
    if store.case_path(folder, case.id).exists():
        store.load_case(folder, case.id)
        print(f"{case.id} already captured; left as it is", file=out)
        return OK
    store.save_case(folder, case)
    print(f"captured {case.id}: {len(case.tests)} held-back test files, in {folder}", file=out)
    return OK


def describe(case: store.Case) -> str:
    last = case.history[-1]["detail"] if case.history else {}
    why = last.get("check") or last.get("control") or ""
    flags = f", flagged: {', '.join(entry['test'] for entry in case.flagged)}" if case.flagged else ""
    return f"{case.id}: {case.state}" + (f" ({why})" if why and case.state == "unhealthy" else "") + flags


def check(args: argparse.Namespace, out: TextIO) -> int:
    folder = store.store_dir(args.repo)
    agent = None if args.no_attempt else agent_command(args)
    transcripts = folder / "transcripts"
    if args.all and agent:
        cap = None if args.agent_cmd else "--max-budget-usd"
        funnel = backfill.run_batch(args.repo, args.budget, agent, args.timeout, transcripts, cap)
        print(json.dumps(funnel, indent=2), file=out)
        return OK
    chosen = (
        [case for case in store.load_cases(folder) if case.state in ("captured", "healthy")]
        if args.all
        else [store.load_case(folder, case_id) for case_id in args.ids]
    )
    for case in chosen:
        backfill.check_case(args.repo, case, agent, args.timeout, transcripts)
        store.save_case(folder, case)
        print(describe(case), file=out)
    return OK


def review(args: argparse.Namespace, out: TextIO) -> int:
    folder = store.store_dir(args.repo)
    case = rule(args.repo, store.load_case(folder, args.id), args.keep, args.drop)
    store.save_case(folder, case)
    print(describe(case), file=out)
    return OK


def measured_with(args: argparse.Namespace, chosen: list[store.Case]) -> tuple[list[str], dict]:
    """The agent command and the instrument as planned, before any trial runs."""
    command = agent_command(args)
    settings = instrument.agent_settings(command, args.model, args.timeout)
    return command, instrument.measure(args.repo, chosen, args.n, settings)


def attempt(
    args: argparse.Namespace,
    chosen: list[store.Case],
    command: list[str],
    transcripts: Path,
    trials: list[Trial],
    budget: float = math.inf,
    strict: bool = False,
) -> str | None:
    """Run n trials of each case into `trials`, which keeps the finished ones when the run is cut short. Returns why
    it stopped before every planned trial ran: "budget", or "agent" when `strict` and a trial's session broke."""
    for case in chosen:
        for _ in range(args.n):
            if not release.affordable([trial.cost_usd for trial in trials], budget):
                return "budget"
            trials.append(run_trial(args.repo, case, command, args.timeout, transcripts))
            if strict and session_broke(trials[-1]):
                return "agent"
    return None


def session_broke(trial: Trial) -> str | None:
    """Why this trial measured an outage and not the plugin; None for a trial that ran to its own end or timed out."""
    if trial.reason == "timeout" or trial.transcript is None:
        return None
    return instrument.broke(trial.transcript.read_text(errors="replace"))


def cut_short(error: BaseException) -> str:
    """How a run that an exception ended is marked in the store."""
    return "interrupted" if isinstance(error, KeyboardInterrupt) else "error"


def record(
    args: argparse.Namespace,
    cases: list[store.Case],
    trials: list[Trial],
    measured: dict,
    previous: dict,
    **marks: object,
) -> dict:
    """The run as the store keeps it: this arm's summary with what it was measured with (the instrument, and the
    plugin's and the runner's version and commit), beside any earlier arms. `marks` adds what sets a run apart: an
    unfinished run's `incomplete`, a release run's kind and budget."""
    summary = report.summarize(cases, trials)
    summary["plugin_dir"] = str(args.plugin_dir or "")
    summary["instrument"] = {
        **measured,
        **instrument.reported([trial.transcript for trial in trials if trial.transcript]),
    }
    summary["plugin"] = instrument.version_of(args.plugin_dir)
    summary["runner"] = instrument.version_of(instrument.RUNNER)
    arms = {**previous.get("arms", {}), args.arm or "": summary}
    ref = args.ref or previous.get("ref") or summary["plugin"]["commit"]
    kept = {name: mark for name, mark in marks.items() if mark is not None}
    return {**report.results(arms, ref, args.n), "at": store.now(), **kept}


def arm_differences(previous: dict, measured: dict) -> list[str]:
    """The parts on which a results file's arms were measured differently from this run. A file whose arms carry no
    instrument was written before runs recorded one, and is checked on n alone."""
    if not previous:
        return []
    arms = previous.get("arms", {}).values()
    held = next((arm["instrument"] for arm in arms if "instrument" in arm), None)
    if held is None:
        return instrument.differences({"n": previous.get("n")}, measured, ("n",))
    return instrument.differences(held, measured, instrument.ARM_PARTS)


def run(args: argparse.Namespace, out: TextIO) -> int:
    folder = store.store_dir(args.repo)
    cases = store.load_cases(folder)
    admitted = {case.id for case in cases if case.state == "admitted"}
    missing = sorted(set(args.case or []) - admitted)
    if missing:
        print(f"error: not admitted cases: {', '.join(missing)}", file=out)
        return STORE_ERROR
    chosen = [case for case in cases if case.id in admitted and (not args.case or case.id in args.case)]
    command, measured = measured_with(args, chosen)
    previous = read_results(args.results) if args.results and args.arm else {}
    differs = ", ".join(arm_differences(previous, measured))
    if differs:
        print(
            f"error: {args.results} holds arms measured with a different {differs}; run this arm at the same {differs}",
            file=out,
        )
        return STORE_ERROR
    transcripts = folder / "transcripts" / store.now().replace(":", "")
    trials: list[Trial] = []
    try:
        attempt(args, chosen, command, transcripts, trials)
    except (KeyboardInterrupt, OSError, subprocess.CalledProcessError) as error:
        store.save_run(folder, record(args, cases, trials, measured, previous, incomplete=cut_short(error)))
        raise
    results = record(args, cases, trials, measured, previous)
    print(report.render(results["arms"][args.arm or ""]), file=out)
    store.save_run(folder, results)
    if args.results:
        args.results.write_text(json.dumps(results, indent=2) + "\n")
        print(f"results: {args.results}", file=out)
    return OK


def pin_command(args: argparse.Namespace, out: TextIO) -> int:
    reference = release.pin(args.repo, store.store_dir(args.repo), args.ids)
    print(f"pinned as the reference set: {', '.join(reference['cases'])}", file=out)
    return OK


def pinned_command(args: argparse.Namespace, out: TextIO) -> int:
    status = release.pinned(args.repo, store.store_dir(args.repo))
    for case_id, state in status.items():
        print(f"{case_id}  pinned, {state}", file=out)
    if not status:
        print("no reference set; pin one with `evalcases.py pin <case>...`", file=out)
    return OK


def release_command(args: argparse.Namespace, out: TextIO) -> int:
    """Measure one plugin checkout against the reference set and append its row. Everything that can refuse the run
    does so before a trial starts; a release that already has a row is read back instead of run again."""
    folder = store.store_dir(args.repo)
    chosen = release.reference_cases(args.repo, folder)
    plugin = instrument.version_of(args.plugin_dir)
    if plugin["version"] is None:
        raise release.Refused("a release run needs --plugin-dir, a plugin checkout whose plugin.json has a version")
    if instrument.dirty(args.plugin_dir):
        raise release.Refused(
            f"{args.plugin_dir} has uncommitted changes, so the commit would not describe what ran; commit or stash them"
        )
    if args.n < 1:
        raise release.Refused("--n must be at least 1")
    command, measured = measured_with(args, chosen)
    rows = store.load_history(folder)
    held = release.recorded(rows, plugin, measured)
    if held is not None:
        print(f"already recorded: {release.name(plugin)} was measured {held['at']}; no trial was run", file=out)
        return compared(rows[: rows.index(held)], held, out)
    stopped = release.stopped_for_budget(store.runs(folder), plugin, measured)
    if stopped is not None and args.budget <= stopped:
        raise release.Refused(
            f"the last run of {release.name(plugin)} stopped for budget at ${stopped:.2f}; "
            "raise the budget or pin fewer cases"
        )
    if not release.affordable([], args.budget):
        raise release.Refused(
            f"the budget of ${args.budget:.2f} is below the estimate for one trial, "
            f"${backfill.FIRST_ATTEMPT_ESTIMATE:.2f}; no trial was run"
        )
    transcripts = folder / "transcripts" / store.now().replace(":", "")
    trials: list[Trial] = []
    marks = {"kind": "release", "budget_usd": args.budget}
    try:
        stop = attempt(args, chosen, command, transcripts, trials, args.budget, strict=True)
    except (KeyboardInterrupt, OSError, subprocess.CalledProcessError) as error:
        store.save_run(folder, record(args, chosen, trials, measured, {}, incomplete=cut_short(error), **marks))
        raise
    results = record(args, chosen, trials, measured, {}, incomplete=stop, **marks)
    summary = results["arms"][""]
    print(report.render(summary), file=out)
    store.save_run(folder, results)
    planned = len(chosen) * args.n
    if stop == "budget":
        print(release.budget_stop([trial.cost_usd for trial in trials], args.budget, planned), file=out)
        return INCOMPLETE
    if stop == "agent":
        last = trials[-1]
        why = session_broke(last) or ""
        print(release.agent_stop(last.case_id, why, last.transcript, len(trials), planned), file=out)
        return INCOMPLETE
    new = release.row(summary, summary["instrument"], plugin, summary["runner"])
    store.append_history(folder, new)
    return compared(rows, new, out)


def compared(rows: list[dict], new: dict, out: TextIO) -> int:
    """Print the row's report against the rows before it, and exit with the regression code when it names one."""
    text, regressed = release.report(rows, new)
    print(text, file=out)
    return REGRESSION if regressed else OK


def read_results(path: Path) -> dict:
    """An earlier arm's results file, or nothing when there is none yet."""
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise store.CaseFileError(path, f"not a results file: {error}") from None
    if not isinstance(found, dict):
        raise store.CaseFileError(path, "not a results file: expected a JSON object")
    return found


def candidates(args: argparse.Namespace, out: TextIO) -> int:
    kept, skipped = backfill.candidates(args.repo, args.max, args.days, args.ref)
    scan = {"scanned": len(kept) + len(skipped), "kept": len(kept), "skipped": len(skipped), "at": store.now()}
    store.save_meta(store.store_dir(args.repo), "backfill", scan)
    listing = {
        **scan,
        "candidates": [vars(change) for change in kept],
        "skipped_changes": [{"fix": change.fix, "pr": change.pr, "subject": change.subject} for change in skipped],
    }
    print(json.dumps(listing, indent=2), file=out)
    return OK


def summary(args: argparse.Namespace, out: TextIO) -> int:
    folder = store.store_dir(args.repo)
    admitted = sum(case.state == "admitted" for case in store.load_cases(folder))
    last = store.last_run(folder)
    if last:
        rates = {arm: entry["solved_rate"] for arm, entry in last.get("arms", {}).items()}
        last = {"at": last.get("at"), "solved_rate": rates.pop("", None) if list(rates) == [""] else rates}
    print(json.dumps({"store": str(folder), "admitted": admitted, "last_run": last}, indent=2), file=out)
    return OK


def listing(args: argparse.Namespace, out: TextIO) -> int:
    for case in store.load_cases(store.store_dir(args.repo)):
        source = case.issue or (f"PR {case.pr}" if case.pr else "no issue")
        print(f"{describe(case)}  [{source}; {len(case.tests)} held-back files]", file=out)
    return OK


def funnel(args: argparse.Namespace, out: TextIO) -> int:
    print(json.dumps(backfill.funnel(store.store_dir(args.repo)), indent=2), file=out)
    return OK


def agent_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--plugin-dir", type=Path, help="the compost checkout under test (default: what is installed)")
    parser.add_argument("--model", help="the model the agent runs on")
    parser.add_argument("--timeout", type=float, default=1800.0, help="seconds per trial before it is stopped")
    parser.add_argument("--agent-cmd", help="replace headless Claude Code: gets the request on stdin, cwd is the clone")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="evalcases.py", description="A project's own eval cases, kept outside the repo.")
    top.add_argument("--repo", type=Path, default=Path("."), help="the project checkout (default: here)")
    commands = top.add_subparsers(dest="command", required=True)
    found = commands.add_parser("where", help="where this project's cases live")
    found.add_argument("--set", nargs="?", const="", help="record this location (no value: record the default)")
    taking = commands.add_parser("capture", help="record a landed change as a captured case")
    taking.add_argument("--fix", required=True, help="the commit that landed: the merge, or the squash commit")
    taking.add_argument("--request-file", required=True, help="the request as the issue stated it")
    taking.add_argument("--source", choices=["issue", "pr-description"], default="issue")
    taking.add_argument("--issue")
    taking.add_argument("--pr", type=int)
    taking.add_argument("--branch")
    taking.add_argument("--start", help="the target before the change landed (default: the fix's first parent)")
    checking = commands.add_parser("check", help="health, controls, then the request-only attempt")
    checking.add_argument("ids", nargs="*")
    checking.add_argument("--all", action="store_true", help="every captured case, and healthy ones not yet attempted")
    checking.add_argument(
        "--budget",
        type=float,
        default=math.inf,
        help="estimated USD target for request-only attempts (--all); each claude attempt is capped at what is left",
    )
    checking.add_argument("--no-attempt", action="store_true", help="skip the paid request-only attempt")
    agent_options(checking)
    ruling = commands.add_parser("review", help="rule keep or drop on each flagged test of a case in review")
    ruling.add_argument("id")
    ruling.add_argument("--keep", nargs="*", default=[])
    ruling.add_argument("--drop", nargs="*", default=[])
    running = commands.add_parser("run", help="run the admitted cases against a compost version")
    running.add_argument("--n", type=int, default=3, help="trials per case")
    running.add_argument("--case", nargs="*", help="only these admitted cases")
    running.add_argument("--results", type=Path, help="also write the results JSON here (prereg.py score reads it)")
    running.add_argument("--arm", help="name this run's arm; runs into one --results file keep each arm")
    running.add_argument(
        "--ref", help="the commit under test (default: the first arm's, else the plugin checkout's HEAD)"
    )
    agent_options(running)
    pinning = commands.add_parser("pin", help="make these admitted cases the reference set a release run measures")
    pinning.add_argument("ids", nargs="+")
    commands.add_parser("pinned", help="the reference set, and whether each case still matches the store")
    releasing = commands.add_parser(
        "release", help="measure one plugin checkout against the reference set and append its row to the history"
    )
    releasing.add_argument("--n", type=int, default=3, help="trials per case")
    releasing.add_argument(
        "--budget",
        type=float,
        required=True,
        help="estimated USD target: the run stops before the trial that would pass it, and writes no row",
    )
    releasing.set_defaults(arm=None, ref=None)
    agent_options(releasing)
    window = commands.add_parser("candidates", help="landed changes in the backfill window, as JSON")
    window.add_argument("--max", type=int, default=50, help="the last N landed changes")
    window.add_argument(
        "--days", type=int, default=90, help="or every change in the last D days, if that reaches further"
    )
    window.add_argument("--ref", help="the branch to scan (default: origin's default branch)")
    commands.add_parser("funnel", help="scanned, captured, healthy, admitted, in review, unhealthy, spend")
    commands.add_parser("summary", help="admitted count and the last run's solved rate, as JSON")
    commands.add_parser("list", help="every case and its state")
    return top


COMMANDS = {
    "where": where,
    "capture": capture_command,
    "check": check,
    "review": review,
    "run": run,
    "pin": pin_command,
    "pinned": pinned_command,
    "release": release_command,
    "candidates": candidates,
    "funnel": funnel,
    "summary": summary,
    "list": listing,
}


def interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    args = parser().parse_args(argv)
    previous = signal.signal(signal.SIGTERM, interrupt)
    try:
        return COMMANDS[args.command](args, out)
    except (store.CaseFileError, RulingError, release.Refused, OSError) as error:
        print(f"error: {error}", file=out)
        return STORE_ERROR
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors="replace") if isinstance(error.stderr, bytes) else error.stderr or ""
        print(f"error: {' '.join(map(str, error.cmd))} failed: {detail.strip()}"[:2000], file=out)
        return STORE_ERROR
    except KeyboardInterrupt:
        print("interrupted: every clone this run made has been removed", file=out)
        return INTERRUPTED
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    sys.exit(main())
