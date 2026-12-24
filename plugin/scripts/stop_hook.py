#!/usr/bin/env python3
# ABOUTME: compost's Stop hook: asks the red stop and the stop guard whether an unattended run may stop, and prints one
# ABOUTME: answer for Claude Code. Any error allows the stop and logs a line. Runs on the plugin's own uv.lock.
"""With no arguments, reads a Stop hook's input on stdin. `stop_hook.py start --base <ref>` is for the run itself: it
records the checkout and base the run works on, and prints whether the red stop is in force."""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parent))

import red_stop
import stop_guard
import transcript

LOG = Path.home() / ".cache" / "compost" / "stop-guard.log"
Judged = TypeVar("Judged")


def decide(hook: dict, client_factory=None) -> dict | None:
    """Claude Code's answer for this stop, or None to say nothing. Every turn of every session reaches here."""
    continuing = bool(hook.get("stop_hook_active"))
    text = transcript.read(hook.get("transcript_path"))
    if text is None:
        if not continuing:
            log("allowed the stop: no transcript on disk")
        return None
    if not any(skill in text for skill in red_stop.RUNS):
        return None
    entries = transcript.entries(text)
    session = str(hook.get("session_id"))
    state = red_stop.load_state(session)
    before = json.dumps(vars(state))
    verdict = red_stop.check(hook, entries, state)
    # The last send-back promised that the next stop goes through, so a give-up is not nudged either.
    may_nudge = (state.nudge_left or not continuing) and not (verdict and verdict.notice)
    nudge = tried(lambda: stop_guard.judge(hook, entries, client_factory)) if may_nudge else None
    state.nudge_left = bool(may_nudge and verdict and verdict.reason and not nudge)
    if json.dumps(vars(state)) != before:
        try:
            red_stop.save_state(session, state)
        except OSError as error:
            # Unsaved, the send-backs would never add up to three.
            verdict = red_stop.broke(verdict.place, error) if verdict else None
    if verdict:
        log(red_stop.line(verdict, session))
    answer = {}
    if reasons := [reason for reason in (verdict.reason if verdict else None, nudge) if reason]:
        answer = {"decision": "block", "reason": "\n\n".join(reasons)}
    if verdict and verdict.notice:
        answer["systemMessage"] = verdict.notice
    return answer or None


def tried(judgment: Callable[[], Judged | None]) -> Judged | None:
    """The answer, or None after an error. A Stop hook must never trap the session, and the stop guard failing must not
    drop what the red stop found, so any failure is logged and counts as nothing to say."""
    try:
        return judgment()
    except Exception as error:  # noqa: BLE001
        log(f"allowed the stop after {type(error).__name__}: {error}")
        return None


def log(line: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as handle:
        handle.write(f"{datetime.now(UTC).isoformat(timespec='seconds')} {line}\n")


def start(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("start",))
    parser.add_argument("--base", required=True, help="the ref the run's branch forked from, such as origin/main")
    args = parser.parse_args(argv)
    try:
        print(red_stop.start(args.base, Path.cwd()))
    except red_stop.RedStopError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def main(stdin=None, client_factory=None, argv: list[str] | None = None) -> int:
    if argv:
        return start(argv)
    answer = tried(lambda: decide(json.load(stdin or sys.stdin), client_factory))
    if answer:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main(argv=sys.argv[1:]))
