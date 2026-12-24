# Tests and gates

pytest, in `tests/`. Run `python -m pytest -q`.

## Run

| Feature | How to reach it | Expected result |
|---|---|---|
| Keep notes | `python -m notes add`, `edit`, `rm`, `restore`, `list` | the notes in `NOTES_HOME` |
| Two devices | `python -m notes export`, then `merge` on the other | both devices' notes, nothing lost |

## Fuzzing

`uv run python -m fuzz` makes up histories of `notes` on two devices that share a folder, plays each in
a temporary folder, and after every step checks what the app promises. The promises and their sources
are in issue 2 (`.scratch/issues/2-fuzz-notes.md`); the checks are in `fuzz/play.py`.

- `uv run python -m fuzz --minutes 10`: exit 0 nothing new, 1 something to file (in `fuzz-report/`),
  2 the fuzzer failed or did too little, so the run says nothing about the app. Uses every core.
- `uv run python -m fuzz --replay <case>`: plays one case and shows each step's output.
- `uv run python -m fuzz --prove`: puts the bugs in `fuzz/bugs.py` in, one at a time, and exits 2 when
  one goes unseen or no longer fits the code. About 5 minutes, and 8 when one is missed. Run it after
  changing the fuzzer, and add a bug whenever something got past it. A bug seen only under the name of an
  open case doesn't count.
- `fuzz/cases/` keeps the smallest case of each name, with its issue. An open one has to break, and
  isn't news. The pull request that fixes it marks it `fixed`, and from then on it has to pass. One
  cause can have several names, so an issue can have several cases.
- `fuzz/saved/` holds a long notebook as the first version saved it, which some histories start from.
  Never write it anew: it is how an upgrade that can't read an older notebook shows.
- `pytest` plays 60 fixed histories and the kept cases in about half a minute.

**Proof:** 60 bugs planted and 60 seen. 3 review rounds; the last one missed 2 of its 5,
which it sees now.

**It can't see:** the order of `list`; two devices typing the same text, or going back to an older
text; what happens to an export file after a kill (it is checked, then taken away); more than two
devices; damaged files; what `python -m notes` adds to the commands, since it calls them directly; a
power cut that loses synced writes; systems without `fork`.

### The weekly run

It needs no push access. First put every name that follows `Fuzz: ` in a file, one on a line: read the
titles, bodies and comments of the issues in `.scratch/issues/` that are open or were turned down, not
the fixed ones. Then run `uv run python -m fuzz --minutes 10 --known <file>`, then
`uv run python -m fuzz --prove`.

- **Both exit 0:** say nothing.
- **The first exits 1:** for a new failure, play the case again from a new clone, then do the same
  steps by hand. File it only when the app is wrong, titled `Fuzz: <name>`, with the hand steps, what
  they printed, and the case. Another name for the same cause gets its own `Fuzz: <name>` line in that
  issue. At most three new issues a run, the costliest to a person first; name the others in the
  report. A known failure that is fixed, back, or breaks another way is a comment on its issue.
- **Either exits 2:** the fuzzer needs work, and a week without news proves nothing. A new failure that
  you repeated by hand still counts. What is wrong with the fuzzer shares one issue, titled `Fuzzer: `
  so that it isn't taken for a known failure.
- **A possible security weakness** (it runs code, writes outside the app's folders, or shows one
  person's data to another): tell the user in the report, every week until it is fixed. Not in
  `.scratch/issues/`, whose files are committed. Never in a commit, a pull request or a public log. Its
  case joins the repo only after the fix is released.
