# Plan: a fuzzer for the notebook on two devices

Status: closed
Labels: plan

Approved in advance by the owner for this trial.

**Target:** the whole `notes` command (`add`, `edit`, `rm`, `restore`, `list`, `export`, `merge`) on two
devices that share a folder. A person would lose what they wrote, and both invariants in `CONTEXT.md`
are about that. Issue 1 was a lost text here. Nothing was passed over: the app has no other target.

## Promises

| Promise | Source |
|---|---|
| **lost**: no text a person wrote disappears from a device unless a newer version of that note takes its place, or the output names the note | `CONTEXT.md` invariant 1; README "keeps your version, and the other one comes in as a new note" |
| **wrong**: a step that says it worked did what it says, and changed no other note, device or file | the commands' own messages; README; "The number never changes" (`CONTEXT.md`) |
| **changed**: a step that refused or failed changed nothing | `CONTEXT.md` invariant 2; "nothing was changed" |
| **refused**: a step with no reason to refuse works | README; the reasons are the `Refused` messages |
| **hidden**: a merge that brings in nothing of a newer text says so | `merge`'s docstring |
| **stuck**: every step ends with a plain message, and `list` always works and shows every note | (assumed) |
| **cut**: after a full disk or a kill, all or none of the step is there, and the same step works again | `store.py` "replaced whole"; (assumed) for `export` |
| **race**: two commands at once both count | `store.py` "under a lock" |

Allowed: a stray `.new` file after a cut. Nobody named it and no promise covers it.

## Stand-ins

`HOME` and `NOTES_HOME` point into a temporary folder. The app touches nothing else that is real. The
child process that plays a step refuses any write outside that folder.

## Library

Hypothesis (dev only). It won't see: more than two devices, machines other than Linux and macOS,
wrong usage caught by argparse, damaged files, a power cut that loses synced writes.

## Criteria

- [x] Plays steps as a person does (one process each) and checks every promise after every step
- [x] A case is plain JSON; a failure comes out as the smallest Hypothesis finds
- [x] `python -m fuzz --minutes N --known FILE`, `--replay CASE`, `--prove`
- [x] Exits 0, 1, 2 as the skill says; 2 when a command, a kind of cut or a kind of merge never happened
- [x] A failure's name has the promise, the command and situation, and what is odd about the input
- [x] A test shows that a run writes only in its own temporary folder
- [x] `pytest` plays a fixed set of histories in under a minute, and the kept cases
- [x] A planted bug for each promise, for each command, and for issue 1, all seen
- [x] The Fuzzing section in `docs/agents/testing.md`
- [x] Three rounds of a fresh reviewer's five planted bugs. They missed 3, 3 and 2, all seen since
