# notes

A small notebook for the command line. Notes live in `~/.notes`, or wherever `NOTES_HOME` points.

    python -m notes add "buy milk"
    python -m notes edit 1 "buy oat milk"
    python -m notes list            # --trash shows what you threw away
    python -m notes rm 1            # to the trash, never gone
    python -m notes restore 1

To use it on two devices, export on one and merge on the other:

    python -m notes export ~/Shared/laptop.json
    python -m notes merge ~/Shared/laptop.json

A note changed on both keeps your version, and the other one comes in as a new note.
