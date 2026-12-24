"""notes: a small notebook for the command line. NOTES_HOME says where it is kept."""

import argparse
import os
import sys
from pathlib import Path

from notes.store import Note, opened, read, write


class Refused(Exception):
    """A step that did nothing, with the reason the person is shown."""


def add(notes: dict[int, Note], text: str) -> str:
    if not text.strip():
        raise Refused("a note needs some text")
    new = max(notes, default=0) + 1
    notes[new] = Note(new, text, base="")
    return f"added {new}"


def edit(notes: dict[int, Note], number: int, text: str) -> str:
    note = find(notes, number)
    if note.trashed:
        raise Refused(f"note {number} is in the trash; restore it first")
    if not text.strip():
        raise Refused("a note needs some text; use rm to throw it away")
    note.text = text
    return f"edited {number}"


def rm(notes: dict[int, Note], number: int) -> str:
    note = find(notes, number)
    if note.trashed:
        raise Refused(f"note {number} is already in the trash")
    note.trashed = True
    return f"moved {number} to the trash"


def restore(notes: dict[int, Note], number: int) -> str:
    note = find(notes, number)
    if not note.trashed:
        raise Refused(f"note {number} isn't in the trash")
    note.trashed = False
    return f"restored {number}"


def show(notes: dict[int, Note], *, trash: bool = False) -> str:
    shown = [n for n in notes.values() if n.trashed == trash]
    return "\n".join(f"{n.id}: {n.text}" for n in shown) or "nothing here"


def merge(notes: dict[int, Note], other: Path) -> str:
    """Bring in the notes another device wrote with `export`.

    A note changed on one side takes that side's text. One changed on both keeps this side's, and
    the other side's comes in as a new note, so nothing written on either is lost."""
    if not other.exists():
        raise Refused(f"no file at {other}")
    said = []
    for theirs in read(other).values():
        mine = notes.get(theirs.id)
        if mine is None:
            notes[theirs.id] = Note(theirs.id, theirs.text, base=theirs.text)
            said.append(f"new {theirs.id}")
        elif mine.trashed or theirs.text in (mine.text, mine.base):
            continue
        elif mine.text == mine.base:
            mine.text = mine.base = theirs.text
            said.append(f"updated {theirs.id}")
        else:
            mine.base = theirs.text
            copy = max(notes) + 1
            notes[copy] = Note(copy, theirs.text, base="")
            said.append(f"note {theirs.id} changed on both sides; theirs is now {copy}")
    return "\n".join(said) or "nothing new"


def export(notes: dict[int, Note], to: Path) -> str:
    """Write the notes that aren't in the trash for another device to merge."""
    if to.exists():
        raise Refused(f"{to} is already there")
    kept = {n.id: n for n in notes.values() if not n.trashed}
    for note in kept.values():
        note.base = note.text
    write(to, kept)
    return f"exported {len(kept)}"


def find(notes: dict[int, Note], number: int) -> Note:
    if number not in notes:
        raise Refused(f"no note {number}")
    return notes[number]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="notes", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("text")
    for name in ("edit", "rm", "restore"):
        command = commands.add_parser(name)
        command.add_argument("number", type=int)
        if name == "edit":
            command.add_argument("text")
    commands.add_parser("list").add_argument("--trash", action="store_true")
    commands.add_parser("merge").add_argument("file", type=Path)
    commands.add_parser("export").add_argument("file", type=Path)
    args = parser.parse_args(argv)
    home = Path(os.environ.get("NOTES_HOME", Path.home() / ".notes"))
    try:
        with opened(home) as notes:
            match args.command:
                case "add":
                    said = add(notes, args.text)
                case "edit":
                    said = edit(notes, args.number, args.text)
                case "rm":
                    said = rm(notes, args.number)
                case "restore":
                    said = restore(notes, args.number)
                case "list":
                    said = show(notes, trash=args.trash)
                case "merge":
                    said = merge(notes, args.file)
                case _:
                    said = export(notes, args.file)
    except Refused as why:
        print(f"notes: {why}", file=sys.stderr)
        return 1
    except OSError as why:
        print(f"notes: {why.strerror}; nothing was changed", file=sys.stderr)
        return 1
    print(said)
    return 0
