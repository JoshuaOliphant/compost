# ABOUTME: compost's Stop hook: asks the stop guard whether an unattended run may stop, prints one answer for Claude Code.
# ABOUTME: Any error allows the stop and logs a line. Runs with `uv run --frozen` on the plugin's own uv.lock.
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import stop_guard
import transcript

LOG = Path.home() / ".cache" / "compost" / "stop-guard.log"


def decide(hook: dict, client_factory=None) -> dict | None:
    if hook.get("stop_hook_active"):
        return None
    text = transcript.read(hook.get("transcript_path"))
    if text is None:
        log("allowed the stop: no transcript on disk")
        return None
    if stop_guard.IMPLEMENT not in text:
        return None
    reason = stop_guard.judge(hook, transcript.entries(text), client_factory)
    return {"decision": "block", "reason": reason} if reason else None


def log(line: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as handle:
        handle.write(f"{datetime.now(UTC).isoformat(timespec='seconds')} {line}\n")


def main(stdin=None, client_factory=None) -> int:
    try:
        verdict = decide(json.load(stdin or sys.stdin), client_factory)
    except Exception as error:  # noqa: BLE001 - a Stop hook must never trap the session; any failure allows the stop.
        log(f"allowed the stop after {type(error).__name__}: {error}")
        return 0
    if verdict:
        print(json.dumps(verdict))
    return 0


if __name__ == "__main__":
    sys.exit(main())
