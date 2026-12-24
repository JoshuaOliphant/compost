# Fuzz: changed: export

Status: open
Labels: bug

`export` writes the file, then saves the notes. When the second write fails it says "nothing was
changed", but the file is there, and trying again is refused because of it.

By hand, a folder in the way of the second write stands in for a full disk:

    A$ notes add beer
    A$ mkdir $NOTES_HOME/notes.new
    A$ notes export a.json               notes: Is a directory; nothing was changed
    A$ ls                                a.json
    A$ rmdir $NOTES_HOME/notes.new
    A$ notes export a.json               notes: a.json is already there

Case: `fuzz/cases/6-*.json`.
