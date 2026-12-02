#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: A project's own eval cases, cut from its merged changes and kept outside the repo: capture, check (health,
# ABOUTME: controls, the request-only attempt), review, run against a compost version, backfill, funnel and summary.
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

from casetools import backfill, report, store
from casetools.capture import capture
from casetools.overspec import RulingError, rule
from casetools.trial import Trial, default_agent_cmd, run_trial

OK, STORE_ERROR, NO_TESTS = 0, 2, 3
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


def git_head(path: Path | None) -> str | None:
    if path is None:
        return None
    found = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return found.stdout.strip() if found.returncode == 0 else None


def run(args: argparse.Namespace, out: TextIO) -> int:
    folder = store.store_dir(args.repo)
    cases = store.load_cases(folder)
    admitted = {case.id for case in cases if case.state == "admitted"}
    missing = sorted(set(args.case or []) - admitted)
    if missing:
        print(f"error: not admitted cases: {', '.join(missing)}", file=out)
        return STORE_ERROR
    previous = read_results(args.results) if args.results and args.arm else {}
    if previous and previous.get("n") != args.n:
        print(f"error: {args.results} holds arms run at n={previous.get('n')}; run this arm at the same n", file=out)
        return STORE_ERROR
    chosen = [case for case in cases if case.id in admitted and (not args.case or case.id in args.case)]
    command = agent_command(args)
    transcripts = folder / "transcripts" / store.now().replace(":", "")
    trials: list[Trial] = []
    for case in chosen:
        for _ in range(args.n):
            trials.append(run_trial(args.repo, case, command, args.timeout, transcripts))
    summary = report.summarize(cases, trials)
    print(report.render(summary), file=out)
    arm = args.arm or ""
    summary["plugin_dir"] = str(args.plugin_dir or "")
    arms = {**previous.get("arms", {}), arm: summary}
    ref = args.ref or previous.get("ref") or git_head(args.plugin_dir)
    results = {**report.results(arms, ref, args.n), "at": store.now()}
    store.save_run(folder, results)
    if args.results:
        args.results.write_text(json.dumps(results, indent=2) + "\n")
        print(f"results: {args.results}", file=out)
    return OK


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
    except (store.CaseFileError, RulingError, OSError) as error:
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
