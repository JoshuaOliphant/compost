# ABOUTME: Reads a Claude Code session transcript for the Stop hook: which skills loaded, who sent each prompt, and the
# ABOUTME: last thing the agent said. Skips entries nobody typed: skill bodies, compaction summaries, sidechains.
import json
import re
from pathlib import Path

# Text Claude Code writes into user entries: <command-name>, <system-reminder>, <teammate-message teammate_id=...>.
INJECTED = re.compile(r"<([a-z][a-z-]*)(?:\s[^>]*)?>.*?</\1>", re.DOTALL)
# A <command-name> entry appears only when the user typed a slash command; a skill Claude loads is a Skill tool_use.
COMMAND = re.compile(r"<command-name>/[^<]+</command-name>")
# Main-thread entries Claude Code writes as user entries that no one typed: skill bodies, compaction summaries.
UNTYPED = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")
IMPLEMENT = "compost:implement"
PAUSE = "compost:pause"
FINISH = "compost:finish"
SIFT = "compost:sift"
# A line of `frontier.py issues`, which prints one for each sub-issue of the issue it is given.
SUB_ISSUE = re.compile(r"^#\d+ (?:done|blocked|taken|ready-for-human|frontier)(?: \[[^]\n]*\])?: ", re.MULTILINE)
# One that a run still has to build: finish lists the others too, to say what it leaves open.
TO_BUILD = re.compile(r"^#\d+ (?:blocked|frontier)(?: \[[^]\n]*\])?: ", re.MULTILINE)
# A task finishing in the background, which a session on the SDK can report with nothing that says who sent it.
NOTICE = re.compile(r"<task-notification(?:\s[^>]*)?>.*?</task-notification>", re.DOTALL)
# The lines implement's short path prints when the user is there to answer, and when they leave
# (references/short-path.md). The first opens a message; the second counts wherever a line starts with it.
ATTENDED = "Attended short path:"
UNATTENDED = re.compile(r"^Unattended short path:", re.MULTILINE)


def read(path: str | None) -> str | None:
    """The transcript's text, or None when the hook input names no file on disk, as in a hosted session that keeps its
    transcript elsewhere (OLI-592)."""
    file = Path(path) if path else None
    return file.read_text(errors="replace") if file and file.is_file() else None


def entries(transcript: str) -> list[dict]:
    parsed = []
    for line in transcript.splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            parsed.append(entry)
    return parsed


def blocks(entry: dict) -> list:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [block for block in content or [] if isinstance(block, dict)]


def loads(entry: dict, skill: str) -> bool:
    if entry.get("isSidechain"):
        return False
    for block in blocks(entry):
        named = (block.get("input") or {}).get("skill")
        if block.get("type") == "tool_use" and block.get("name") == "Skill" and named == skill:
            return True
        command = f"<command-name>/{skill}</command-name>"
        if entry.get("type") == "user" and block.get("type") == "text" and command in block.get("text", ""):
            return True
    return False


def prompt(entry: dict) -> list[str]:
    """The text of a main-thread user entry that can start a turn, or of a message the user sent while a turn was
    running, which Claude Code records as an attachment; tool results and UNTYPED entries carry none."""
    if queued := queued_message(entry):
        entry = {"message": {"content": queued.get("prompt")}}
    elif entry.get("type") != "user" or any(entry.get(flag) for flag in UNTYPED):
        return []
    return [block.get("text", "") for block in blocks(entry) if block.get("type") == "text"]


def queued_message(entry: dict) -> dict | None:
    """The attachment that holds a message sent mid-turn. A task notification is queued the same way in another mode."""
    held = entry.get("attachment")
    if entry.get("type") != "attachment" or entry.get("isSidechain") or not isinstance(held, dict):
        return None
    return held if held.get("type") == "queued_command" and held.get("commandMode") == "prompt" else None


def sent_by_user(entry: dict, texts: list[str]) -> bool:
    """Whether the user sent a prompt or slash command, as opposed to Claude Code injecting it (<task-notification>).

    An entry's `origin` is Claude Code's own record of the sender, so it decides when present: a host that wraps the
    user's message whole (a Claude Projects <wake>) leaves no text for the tag rule, which only judges entries without.
    """
    recorded = queued_message(entry) or entry
    if "origin" in recorded:
        origin = recorded["origin"]
        return isinstance(origin, dict) and origin.get("kind") == "human"
    return any(COMMAND.search(text) or INJECTED.sub("", text).strip() for text in texts)


def typed(entry: dict) -> bool:
    """Whether this entry is a message or slash command the user sent."""
    texts = prompt(entry)
    return bool(texts) and sent_by_user(entry, texts)


def unattended(since: list[dict], ended_by: str | None = None) -> bool:
    """Whether a run whose load came just before `since` is still on, with the latest prompt not from a user who is
    there. A user is there from a message of theirs until the agent says they left (an `Unattended short path:` line)
    or a `claude -p` message comes in.

    Loading `ended_by` always ends the run. Pause ends it only while the user is there: a pause the agent starts on its
    own is how an unattended run would slip out of the Stop hook, which is the case the hook exists for.
    """
    there = answering = False
    for entry in since:
        if prompt(entry):
            answering = present(entry)
            there = present(entry) or (there and not sent_by_another(entry))
        if says_they_left(entry):
            there = False
        if (ended_by and loads(entry, ended_by)) or (there and loads(entry, PAUSE)):
            return False
    return not (there and answering)


def implement_loads(transcript: list[dict]) -> list[int]:
    """The indexes of the entries that load implement, in order."""
    return [index for index, entry in enumerate(transcript) if loads(entry, IMPLEMENT)]


def attended_short_path(transcript: list[dict], since: int = 0) -> bool:
    """Whether the latest implement load, at or after entry `since`, started a short path whose user is there.

    The agent says so with the line that opens its first words after the load, when the prompt that led to the load was
    the user's, or its first words after a later message of the user's. Anywhere else the line counts for nothing, so a
    run can't talk its way past a hook that held it, and quoting the line says nothing. A reload the agent makes keeps
    the chance only while the user is there or it hasn't spoken since they wrote. Once the agent says they left, or a
    message comes in through `claude -p`, which has nobody to be there, only a new message of the user's opens it again.
    A run on several issues has no short path, so there the line never counts: not until finish has loaded and the user
    has written again. The user writing is not enough, since "go on with both" reads the same as a new request here,
    and a run held by mistake costs one nudge, where one let go by mistake has no hook left."""
    latest = -1
    wrote = may_say = here = False  # the user wrote since the last load; the next words may say so; they did
    batch = finished = False  # the run is on several issues; finish loaded and the user hasn't written since
    for index, entry in enumerate(transcript):
        if prompt(entry):
            wrote = present(entry)
            batch = batch and not (wrote and finished)
            finished = finished and not wrote
            may_say = wrote and not batch
            here = here and not sent_by_another(entry)
        finished = (finished or loads(entry, FINISH)) and not (loads(entry, SIFT) or prints(entry, TO_BUILD))
        if loads(entry, SIFT) or prints(entry, SUB_ISSUE):
            batch, may_say, here = True, False, False
        if loads(entry, IMPLEMENT):
            may_say = not batch and (wrote or here or may_say)
            latest, finished, wrote, here = index, False, False, False
        if words := "\n".join(said(entry)).strip():
            if says_they_left(entry):
                wrote = here = False
            elif words.startswith(ATTENDED):
                here = here or may_say
            may_say = False
    return here and latest >= since


def says_they_left(entry: dict) -> bool:
    return bool(UNATTENDED.search("\n".join(said(entry))))


def prints(entry: dict, line: re.Pattern) -> bool:
    """Whether this entry holds the result of a main-thread tool call with such a line."""
    return any(
        line.search(block.get("text", ""))
        for result in ([] if entry.get("isSidechain") else blocks(entry))
        if result.get("type") == "tool_result"
        for block in blocks({"message": result})
    )


def present(entry: dict) -> bool:
    """Whether a person sent this entry, and so can be there to answer."""
    return typed(entry) and not headless(entry)


def sent_by_another(entry: dict) -> bool:
    """Whether a prompt came from a script or another program, and not from the user or from Claude Code itself."""
    text = "".join(prompt(entry))
    if text.strip() and not NOTICE.sub("", text).strip():
        return False
    return not present(entry) and (typed(entry) or headless(entry))


def headless(entry: dict) -> bool:
    """Whether a prompt came in through `claude -p` or the Agent SDK with no record of who sent it.
    The entrypoint decides when there is one, since an app a person types in can be built on the SDK. A sender on record
    who isn't the user, such as a subagent reporting back, doesn't mean that the user left."""
    if (queued_message(entry) or entry).get("origin"):
        return False
    return str(entry.get("entrypoint") or entry.get("promptSource")).startswith("sdk")


def said(entry: dict) -> list[str]:
    """What a main-thread assistant entry tells the user."""
    if entry.get("type") != "assistant" or entry.get("isSidechain"):
        return []
    return [block["text"] for block in blocks(entry) if block.get("type") == "text" and block.get("text")]


def final_message(transcript: list[dict]) -> str:
    last_id, texts = None, []
    for entry in transcript:
        if not (spoken := said(entry)):
            continue
        message_id = entry["message"].get("id")
        if message_id != last_id:
            last_id, texts = message_id, []
        texts.extend(spoken)
    return "\n".join(texts)
