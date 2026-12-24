# Fuzz: lost: export: writes over the .new file beside it

Status: open
Labels: bug

`write` keeps its scratch copy at the file's name with `.new` in place of its ending, even in the
folder a person exports to. A file of theirs with that name is replaced, then moved away.

    A$ notes export list.new             exported 1
    A$ notes export list.json            exported 1
    A$ ls                                list.json        (list.new is gone)

An export that is itself named `x.new` is written in place, so a kill leaves half a file.

Cases: `fuzz/cases/7-*.json`.
