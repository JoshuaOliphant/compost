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
PAUSE = "compost:pause"
# The line implement's short path prints when the user is there to answer (references/short-path.md).
ATTENDED_SHORT_PATH = re.compile(r"^Attended short path:", re.MULTILINE)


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
    """Whether a run whose load came just before `since` is still on, with the latest prompt not from the user.

    Loading `ended_by` always ends it. Pause ends it only once the user has sent a message in it: a pause the agent
    starts on its own is how an unattended run would slip out of the Stop hook, which is the case the hook exists for.
    """
    attended = False
    for entry in since:
        attended = attended or typed(entry)
        if (ended_by and loads(entry, ended_by)) or (attended and loads(entry, PAUSE)):
            return False
    prompts = [entry for entry in since if prompt(entry)]
    return not (prompts and typed(prompts[-1]))


def attended_short_path(transcript: list[dict], load: int) -> bool:
    """Whether the run loaded at entry `load` said the user is there for it, which counts only when the last message
    before the load, or the load itself, was one the user typed: a scheduled run has nobody to be there."""
    asked = next((entry for entry in reversed(transcript[: load + 1]) if prompt(entry)), None)
    if asked is None or not typed(asked):
        return False
    return any(ATTENDED_SHORT_PATH.search(text) for entry in transcript[load + 1 :] for text in said(entry))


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
