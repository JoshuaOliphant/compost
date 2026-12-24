# Fuzz: lost: merge: both changed, mine exported since

Status: open
Labels: bug

Merging replaces text that was exported but that the other device never saw. "updated 1" is all it says.

    A$ notes add beer                    added 1
    A$ notes export a.json               exported 1
    B$ notes add oats                    added 1
    B$ notes export b.json               exported 1
    A$ notes merge b.json                updated 1
    A$ notes list                        1: oats          (beer is in neither list)

It should say "note 1 changed on both sides; theirs is now 2". The same happens to an edit: B merges
A's note, edits it and exports. A exports again with no change. B merges that, and its edit is gone.

And merging the same file again after an export and an edit brings its text in a second time.

Cause: `export` sets `base = text`, "the text both devices last agreed on", before the other device
has merged anything.

Cases: `fuzz/cases/3-*.json`.
