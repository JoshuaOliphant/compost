# Fuzz: hidden: merge: new text, mine in the trash

Status: open
Labels: bug

When a note is in the trash here and has new text on the other device, `merge` says "nothing new".

    A$ notes add beer; notes export a.json
    B$ notes merge a.json; notes rm 1
    A$ notes edit 1 "beer, and call Ann"; notes export a2.json
    B$ notes merge a2.json               nothing new
    B$ notes list --trash                1: beer

`CONTEXT.md`: text written on any device is never lost without the command saying so. The text is
still on A and in the file. Two different notes that got the same number are hit as well.

Case: `fuzz/cases/5-*.json`.
