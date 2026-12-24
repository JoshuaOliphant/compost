# Fuzz: stuck: add: no plain message: undecodable

Status: open
Labels: bug, small

Text with a byte that isn't UTF-8 ends in a traceback in place of a message. Nothing is changed.

    A$ notes add $'caf\xe9'              UnicodeEncodeError: 'utf-8' codec can't encode character
    A$ notes list                        nothing here

`edit` does the same. Cases: `fuzz/cases/8-*.json`.
