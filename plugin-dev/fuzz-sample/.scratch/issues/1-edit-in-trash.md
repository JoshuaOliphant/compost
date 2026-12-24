# Editing a note in the trash replaces its text without a word

Status: closed
Labels: bug

`edit 3 "x"` said "edited 3" for a note that was in the trash. `list` didn't show it, so I thought
the edit had failed, and the old text was gone when I restored it.

Fixed: `edit` refuses a note in the trash and says to restore it first.
