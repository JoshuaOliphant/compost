# ABOUTME: The stop guard: in a compost:implement run, a stop that waits on the user for anything but an allowed stop.
# ABOUTME: A run ends when finish loads, or pause after a user message; a message the user sent during it makes waiting fine.
# ABOUTME: Jev's stop-guard tool judges the final message. stop_hook.py asks it, and allows the stop on any error.
import re

from transcript import blocks, final_message, loads, prompt, sent_by_user

IMPLEMENT = "compost:implement"
FINISH = "compost:finish"
PAUSE = "compost:pause"
# The block implement prints from the parent's Run contract: this line, one "- <stop>" line per stop, a blank line.
CONTRACT_STOPS = re.compile(r"^Run contract stops:[ \t]*\n((?:- .*(?:\n|$))*)", re.MULTILINE)


def reason(contract_stops: list[str] | None = None) -> str:
    from jevtools import meta

    return (
        "compost stop-guard: this implement run is unattended, and your last message waits on the user for something "
        f"outside the allowed stops ({'; '.join(meta.allowed_stops(contract_stops or []))}). Decide it yourself, post "
        "a ruling as an issue comment (what, why, cost if wrong), and continue."
    )


def implement_loads(transcript: list[dict]) -> list[int]:
    """The indexes of the entries that load implement, in order."""
    return [index for index, entry in enumerate(transcript) if loads(entry, IMPLEMENT)]


def since_implement(transcript: list[dict]) -> list[dict] | None:
    """The entries after the latest implement load, or None when implement never loaded."""
    starts = implement_loads(transcript)
    return transcript[starts[-1] + 1 :] if starts else None


def unattended_run(transcript: list[dict]) -> bool:
    """An implement run is on (not ended since it loaded) and the user did not send the latest prompt since.

    Finish always ends the run. Pause ends it only once the user has sent a message in it: a pause the agent starts
    on its own is how an unattended run would slip out of the guard, which is the case the guard exists for.
    """
    since = since_implement(transcript)
    if since is None:
        return False
    attended = False
    for entry in since:
        attended = attended or bool((texts := prompt(entry)) and sent_by_user(entry, texts))
        if loads(entry, FINISH) or (attended and loads(entry, PAUSE)):
            return False
    prompts = [(entry, texts) for entry in since if (texts := prompt(entry))]
    return not (prompts and sent_by_user(*prompts[-1]))


def first_contract_block(entries: list[dict]) -> list[str] | None:
    """The stops in the first Run contract block a main-thread assistant entry printed, or None when none did."""
    for entry in entries:
        if entry.get("type") != "assistant" or entry.get("isSidechain"):
            continue
        for block in blocks(entry):
            if block.get("type") == "text" and (match := CONTRACT_STOPS.search(block.get("text", ""))):
                return [line.removeprefix("- ").strip() for line in match.group(1).splitlines()]
    return None


def contract_stops(transcript: list[dict]) -> list[str]:
    """The stops in the first Run contract block printed since implement last loaded, narrowed by the first block.

    The first block in the transcript, printed after the first implement load, is the ceiling: a run can't widen its
    own stops by printing another block later, even after loading implement again. A later load's block can only
    narrow them.
    """
    starts = implement_loads(transcript)
    if not starts:
        return []
    latest = first_contract_block(transcript[starts[-1] + 1 :]) or []
    ceiling = first_contract_block(transcript[starts[0] + 1 :]) or []
    return [stop for stop in latest if stop in ceiling]


def judge(hook: dict, transcript: list[dict], client_factory=None) -> str | None:
    """Why the run is sent back, or None to let it stop. Every turn of every session can reach here, so Jev and the SDK
    load only once there is a message to judge."""
    if not unattended_run(transcript):
        return None
    message = hook.get("last_assistant_message") or final_message(transcript)
    if not message.strip():
        return None
    import asyncio

    import jev
    from jevtools.core import open_client

    stops = contract_stops(transcript)
    payload = {"message": message, "contract_stops": stops}
    judgment = asyncio.run(jev.run("stop-guard", payload, client_factory or open_client))
    return reason(stops) if judgment["block"] else None
