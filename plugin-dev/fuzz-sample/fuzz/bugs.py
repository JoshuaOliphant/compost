"""Bugs that `--prove` puts in the app one at a time: what goes wrong, the file, the code, the bug."""

BUGS = [
    ("issue 1: edit replaces a note in the trash", "cli",
     'raise Refused(f"note {number} is in the trash; restore it first")', "pass"),
    # lost
    ("merge puts theirs over mine when both changed", "cli", "elif mine.text == mine.base:", "elif True:"),
    ("merge drops theirs when both changed", "cli", 'notes[copy] = Note(copy, theirs.text, base="")', "pass"),
    ("rm deletes the note", "cli", "note.trashed = True", "del notes[number]"),
    ("add uses a trashed note's number", "cli", "max(notes, default=0)", "len([n for n in notes.values() if not n.trashed])"),
    # wrong
    ("edit changes the first note", "cli", "note.text = text\n", "next(iter(notes.values())).text = text\n"),
    ("edit saves the text stripped", "cli", "note.text = text\n", "note.text = text.strip()\n"),
    ("restore brings back every note", "cli", "note.trashed = False",
     "[setattr(n, 'trashed', False) for n in notes.values()]"),
    ("export shares the trash too", "cli", "for n in notes.values() if not n.trashed}", "for n in notes.values()}"),
    ("export leaves the newest note out", "cli", "write(to, kept)", "write(to, dict(list(kept.items())[:-1]))"),
    ("merge names the wrong copy", "cli", "theirs is now {copy}", "theirs is now {copy + 1}"),
    ("merge brings the same file in twice", "cli", "else:\n            mine.base = theirs.text", "else:"),
    # changed
    ("rm on a trashed note restores it, then refuses", "cli",
     'raise Refused(f"note {number} is already in the trash")',
     'note.trashed = False; write(Path(os.environ.get("NOTES_HOME", Path.home() / ".notes")) / "notes.json", notes); '
     'raise Refused("already in the trash")'),
    ("export writes over a file", "cli", "if to.exists():", "if False:"),
    # refused
    ("restore refuses the newest note", "cli", "if not note.trashed:", "if not note.trashed or number == max(notes) > 1:"),
    ("merge refuses a file with nothing new", "cli", 'return "\\n".join(said) or "nothing new"',
     'if not said: raise Refused("nothing new")\n    return "\\n".join(said)'),
    # hidden
    ("merge ignores a newer text", "cli", "mine.text = mine.base = theirs.text", "continue"),
    ("merge changes a note and doesn't say so", "cli", 'said.append(f"updated {theirs.id}")', "pass"),
    ("list leaves the last note out", "cli", 'for n in shown) or', "for n in shown[:9 if trash else 2]) or"),
    # stuck
    ("list fails on an empty trash", "cli", 'for n in shown) or "nothing here"', "for n in shown) or shown[0].text"),
    ("merge fails without a message", "cli", 'raise Refused(f"no file at {other}")', "raise KeyError(other)"),
    # cut
    ("notes are written in place", "store", 'path.with_suffix(".new")', "path"),
    ("a stopped command leaves its lock", "store", "fcntl.flock(lock, fcntl.LOCK_EX)",
     'open(home / "busy", "x").close(); import atexit; atexit.register(os.remove, home / "busy")'),
    ("a full disk is reported as success", "cli",
     'print(f"notes: {why.strerror}; nothing was changed", file=sys.stderr)\n        return 1', 'print("saved 1"); return 0'),
    # race
    ("no lock", "store", "fcntl.flock(lock, fcntl.LOCK_EX)", "pass"),
    ("the lock comes after the read", "store", '''fcntl.flock(lock, fcntl.LOCK_EX)
        notes = read(home / "notes.json")''', '''notes = read(home / "notes.json")
        fcntl.flock(lock, fcntl.LOCK_EX)'''),
    # tried after the first proof; the first two went unseen
    ("the tenth note takes the ninth's number", 'cli',
     'new = max(notes, default=0) + 1',
     'new = min(max(notes, default=0) + 1, 9)'),
    ('long text is cut at 200', 'cli',
     'notes[new] = Note(new, text,',
     'notes[new] = Note(new, text[:200],'),
    ('a merged-in note has no agreed text', 'cli',
     'Note(theirs.id, theirs.text, base=theirs.text)',
     'Note(theirs.id, theirs.text, base="")'),
    ('restore brings back the agreed text', 'cli',
     'note.trashed = False',
     'note.trashed = False; note.text = note.base or note.text'),
    ('a refusal exits 0', 'cli',
     'print(f"notes: {why}", file=sys.stderr)\n        return 1',
     'print(f"notes: {why}", file=sys.stderr)\n        return 0'),
    ('merge stops after the first conflict', 'cli',
     'said.append(f"note {theirs.id} changed on both sides; theirs is now {copy}")',
     'said.append(f"note {theirs.id} changed on both sides; theirs is now {copy}"); break'),
    ('merge numbers a copy like a trashed note', 'cli',
     'copy = max(notes) + 1',
     'copy = max(n.id for n in notes.values() if not n.trashed) + 1'),
    ('export forgets merged copies', 'cli',
     'kept = {n.id: n for n in notes.values() if not n.trashed}',
     'kept = {n.id: n for n in notes.values() if not n.trashed and (n.base or n.id == 1)}'),
    ('rm forgets what was agreed', 'cli',
     'note.trashed = True',
     'note.trashed = True; note.base = ""'),
    # planted by the first reviewer, who hadn't seen this list; the last four went unseen
    ("two copies in one merge get the same number", "cli", "said = []", "said = []; copy = max(notes, default=0) + 1",
     "copy = max(notes) + 1", "pass"),
    ("what is saved after the lock is let go", "store", """        yield notes
        if notes != before:
            write(home / "notes.json", notes)""", """        yield notes
    if notes != before:
        write(home / "notes.json", notes)"""),
    ("a new version can't tell what an older one had in the trash", "store",
     'Note(**n) for n in json', 'Note(n["id"], n["text"], n["base"], n.get("in_trash", False)) for n in json',
     "[asdict(n) for", '[{**asdict(n), "in_trash": n.trashed} for'),
    ("the trash is emptied after 30 days", "store", "    trashed: bool = False\n", "    trashed: bool = False\n    at: float = 0\n",
     "        yield notes\n", """        for n in [n for n in notes.values() if n.trashed and n.at and time.time() - n.at > 30 * 86400]:
            del notes[n.id]
        yield notes
        for n in notes.values():
            n.at = (n.at or time.time()) if n.trashed else 0\n""", "import os\n", "import os\nimport time\n"),
    ("list shows the last 50", "cli", "for n in shown) or", "for n in shown[-50:]) or"),
    ("merge never ends", "cli", 'return "\\n".join(said) or "nothing new"',
     'while len(said) == 2: pass\n    return "\\n".join(said) or "nothing new"'),
    # planted by the second reviewer; all but the first two went unseen
    ("a copy's number counts the notes", "cli", "copy = max(notes) + 1", "copy = len(notes) + 1"),
    ("the trash is emptied by date", "store", "        yield notes\n", """        for n in [n for n in notes.values() if n.trashed]:
            if datetime.date.today() > datetime.date.fromtimestamp(path.stat().st_mtime) + datetime.timedelta(30):
                del notes[n.id]
        yield notes\n""", '        notes = read(home / "notes.json")', '        path = home / "notes.json"\n        notes = read(path)',
     "import os\n", "import datetime\nimport os\n"),
    ("export clears the shared folder", "cli", "    write(to, kept)\n",
     "    for old in to.parent.glob('*.json'): old.unlink()\n    write(to, kept)\n"),
    ("merge can't read an older version's export", "store", "json.dump([asdict(n) for n in notes.values()], f,",
     'json.dump({"version": 2, "notes": [asdict(n) for n in notes.values()]}, f,',
     'return {n["id"]: Note(**n) for n in json.loads(path.read_text(encoding="utf-8"))}',
     """saved = json.loads(path.read_text(encoding="utf-8"))
    if path.name == "notes.json" and isinstance(saved, list):
        saved = {"notes": saved}
    return {n["id"]: Note(**n) for n in saved["notes"]}"""),
    ("very long text is cut", "cli", "notes[new] = Note(new, text,", "notes[new] = Note(new, text[:500],"),
    ("merge mixes up the numbers", "cli", "note {theirs.id} changed on both sides; theirs is now {copy}",
     "note {copy} changed on both sides; theirs is now {theirs.id}"),
    # planted by the third reviewer; the first, a variant of the fourth, and the next two went unseen
    ("a failed command still saves", "store", "        yield notes\n        if notes != before:\n            write(home / \"notes.json\", notes)",
     "        try:\n            yield notes\n        finally:\n            write(home / \"notes.json\", notes)"),
    ("merge takes a change of capitals for the same text", "cli", "theirs.text in (mine.text, mine.base)",
     "theirs.text.casefold() in (mine.text.casefold(), mine.base.casefold())"),
    ("the trash keeps the last 50", "cli", "    note.trashed = True\n", """    note.trashed = True
    for old in [n.id for n in notes.values() if n.trashed][:-50]:
        del notes[old]\n"""),
    ("a failed export says it's done", "cli", "    write(to, kept)\n",
     "    try:\n        write(to, kept)\n    except OSError:\n        return \"couldn't write it\"\n"),
    ("a second command doesn't wait for the lock", "store", "fcntl.flock(lock, fcntl.LOCK_EX)",
     "try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)\n        except OSError: pass"),
    ("the default home depends on the folder", "cli", 'Path.home() / ".notes"', '"~/.notes"'),
]  # fmt: skip
CALLS = ["add(notes, args.text)", "edit(notes, args.number, args.text)", "rm(notes, args.number)",
         "restore(notes, args.number)", "show(notes, trash=args.trash)", "merge(notes, args.file)",
         "export(notes, args.file)"]  # fmt: skip
BUGS += [
    (f"{c.split('(')[0]} stops working", "cli", f"said = {c}", 'raise Refused("not now")')
    for c in CALLS
]
