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
# The lines implement's short path prints when the user is there to answer, and when they leave
# (references/short-path.md). The latest one holds.
SHORT_PATH = re.compile(r"^(Attended|Unattended) short path:", re.MULTILINE)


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
        if typed(entry):
            there = present(entry)
        if "Unattended" in short_path_lines(entry):
            there = False
        if (ended_by and loads(entry, ended_by)) or (there and loads(entry, PAUSE)):
            return False
    return not (there and answering)


def implement_loads(transcript: list[dict]) -> list[int]:
    """The indexes of the entries that load implement, in order."""
    return [index for index, entry in enumerate(transcript) if loads(entry, IMPLEMENT)]


def attended_short_path(transcript: list[dict], since: int = 0) -> bool:
    """Whether the latest implement load, at or after entry `since`, started a short path whose user is there.

    The agent says so in its first words after the load, when the prompt that led to the load was the user's, or in its
    first words after a later message of the user's. Anywhere else the line counts for nothing, so a run can't talk its
    way past a hook that held it. A reload the agent makes keeps the chance only while the user is there or it hasn't
    spoken since they wrote. Once the agent says they left, or a message comes in through `claude -p`, which has nobody
    to be there, only a new message of the user's opens it again."""
    latest = -1
    wrote = may_say = here = False  # the user wrote since the last load; the next words may say so; they did
    speaking: list[str | None] = []
    for index, entry in enumerate(transcript):
        if prompt(entry):
            wrote = may_say = present(entry)
            here, speaking = here and (wrote or not typed(entry)), []
        if loads(entry, IMPLEMENT):
            may_say = wrote or here or (may_say and not speaking)
            latest, wrote, here, speaking = index, False, False, []
        if not said(entry):
            continue
        speaking = speaking or [entry["message"].get("id")]
        may_say = may_say and speaking == [entry["message"].get("id")]
        for line in short_path_lines(entry):
            here = line == "Attended" and (here or may_say)
            may_say, wrote = may_say and here, wrote and here
    return here and latest >= since


def short_path_lines(entry: dict) -> list[str]:
    """Which of the two short path lines an entry prints, in order."""
    return SHORT_PATH.findall("\n".join(said(entry)))


def present(entry: dict) -> bool:
    """Whether a person sent this entry, and so can be there to answer."""
    return typed(entry) and not headless(entry)


def headless(entry: dict) -> bool:
    """Whether a prompt came in through `claude -p` or the Agent SDK with no record that a person sent it.
    The entrypoint decides when there is one, since an app a person types in can be built on the SDK."""
    if "origin" in (queued_message(entry) or entry):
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
