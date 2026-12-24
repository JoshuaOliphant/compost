#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: Times a repo's recorded gates and marks the fast ones (`time`), or runs all the fast ones (`run`).
# ABOUTME: Reads and writes docs/agents/testing.md through gate_record.py. Stdlib only.
"""CLI: `fast_gates.py time` runs each gate in docs/agents/testing.md once and writes its Time and Speed there.
`fast_gates.py run` runs every gate marked fast, whatever fails, and ends with the list of the ones that failed.

Exit codes: 0 every gate passed, 1 one failed or the time ran out, 2 there is nothing to run."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("time", "run"))
    parser.add_argument("--repo", type=Path, default=Path("."), help="the checkout to run in (default: here)")
    args = parser.parse_args(argv)
    doc = args.repo / gate_record.TESTING_DOC
    recorded = gate_record.rows(doc.read_text()) if doc.is_file() else []
    if not recorded:
        print(f"{doc} records no gate", file=sys.stderr)
        return 2
    names = [row.name for row in recorded]
    if shared := sorted({name for name in names if names.count(name) > 1}):
        print(f"{doc} has more than one gate named {', '.join(shared)}; give each its own name", file=sys.stderr)
        return 2
    return time_gates(doc, recorded, args.repo) if args.command == "time" else run(recorded, args.repo)


def time_gates(doc: Path, recorded: list[gate_record.Row], repo: Path) -> int:
    timed, failed = gate_record.time_gates(recorded, repo)
    text = doc.read_text()
    marked, ours = gate_record.mark(recorded, timed, gate_record.program_marks(text))
    doc.write_text(gate_record.write(text, marked, ours))
    for row in marked:
        print(f"{row.name}: {'not timed' if row.seconds is None else f'{row.seconds:g} s'}, {row.speed or 'no mark'}")
    if not any(row.fast for row in marked):
        print(f"No gate fits in {gate_record.BUDGET:g} seconds, so the red stop has nothing to run in this repo.")
    return report(failed)


def run(recorded: list[gate_record.Row], repo: Path) -> int:
    result = gate_record.run_fast(recorded, repo, gate_record.BUDGET)
    if not (result.ran or result.timed_out):
        print("No gate is marked fast.", file=sys.stderr)
        return 2
    if result.slow:
        print(f"Not run, because they are slow: {', '.join(result.slow)}")
    if result.timed_out:
        print(f"Stopped: the fast gates took longer than {gate_record.BUDGET:g} seconds.")
    print(f"Passed: {', '.join(name for name in result.ran if name not in result.failed_names) or 'none'}")
    return report(result.failed) or int(result.timed_out)


def report(failed: list[gate_record.Failure]) -> int:
    for failure in failed:
        print(f"\n{failure.name} failed:\n{failure.output.rstrip()}")
    if failed:
        print(f"\nFailed:\n{gate_record.failure_list(failed)}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
