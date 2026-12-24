# Fuzz: refused: add: starts with a dash

Status: open
Labels: bug, small

A$ notes add "-x"                    notes add: error: the following arguments are required: text
    A$ notes add -- "-x"                 added 1

The text was given, and nothing in the message or the README says that `--` helps. "- x" works.
`edit` does the same. Cases: `fuzz/cases/9-*.json`.
