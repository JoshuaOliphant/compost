# Fuzz: lost: merge: older

Status: open
Labels: bug

Merging an older export after a newer one puts the old text back as if it were news. The next
export carries it to the first device too, and the new text is gone from both.

    A$ notes add v1; notes export 1.json
    A$ notes edit 1 v2; notes export 2.json
    B$ notes merge 2.json                new 1
    B$ notes merge 1.json                updated 1
    B$ notes list                        1: v1
    B$ notes export b.json
    A$ notes merge b.json                updated 1
    A$ notes list                        1: v1

When this side has changed the note since, the old text comes in as a needless copy instead.

Cause: a note keeps one `base` text and nothing that says which of two texts is newer.

Cases: `fuzz/cases/4-*.json`.
