# PR body

The pull request is the record a reviewer audits. Every decision made without the user appears
here, with enough of the reason to judge it. Keep it factual: do not hide skipped validation,
unproven facts, or judgment calls.

```md
## Goal

<One or two sentences: what this change does for whom, in the domain's words. Link the issue.>

## Decisions

- <Ruling>: <why>. Cost if wrong: <what breaks or has to be redone>. (<link to the issue comment>)
- <Assumption taken instead of asking>: <why it was the careful reading>.

## Changes

- <Behavior that changed, not a file list. Name files only where a reviewer needs to look.>
- <What was removed or replaced, with no shim left behind.>

<Optional: one sketch (a call tree, diff sketch, or file tree) when the change has a shape worth
seeing. Pick the smallest view that makes the key point clear.>

## Validation

- Suite: `<command>`: <N passed, 0 failed> on the branch, and <N passed> on the merge result
  with `<target>`, or "`<target>` at `<sha>` is an ancestor of HEAD, so the branch run is the
  merge-result run".
- Gates: <each gate and its result>. Coverage <N>%<, with proposed exclusions listed under Risk>.
- Acceptance criteria:

  | AC | Test | Result |
  |---|---|---|
  | AC-1 | `tests/test_x.py::test_name[case-id]` | pass |

- Screenshots: <frontend work only, from verify's Screenshots list: per changed screen, the AC-N,
  its raw URL on the `screenshots/<branch>` branch as an image, and what it shows; else "None.">
- Safety fact: <the one fact the change is safe because of>. Reached <rung>: <proof summary,
  or the script to re-run>.

## Risk

- Door: <one-way or two-way>; blast radius: <what this change can break, and for whom>.
- <Anything unproven, with the rung it reached.>
- <Anything deferred, with the issue that tracks it.>
- Flaky: <each e2e test from verify's Flaky list that passed only on its rerun, with its filed issue.>
- <Coverage exclusions proposed and why the lines earn no test.>
- <"verify stamp not on the remote", when step 5's check found the notes push missing.>
- Red stop: <per issue with a `## Red stop record` comment: "sent back <n> times on <gates>", and "gave up with
  <gates> failing" when it did, green since or not; left out when no issue, and no run without an issue, has one.>
- Locked files: <each change a ruling says the run wanted and a lock refused: the file, the change, and why; left out
  when there is none.>
- Gate drift: <each `gate_drift.py` gate change as kind, path, detail, with its ruling, and any base gate
  that failed on this branch>, or "None: the branch edits none of its own checks."

Closes #<parent>, closes #<sub-issue>, closes #<sub-issue>
```

`compost:finish` adds the proof block under the `Closes` line with `ready.py write`. It says which commits
verify and review covered, for the reader and for the ready check. Nobody writes or edits it by hand.

The `Closes` line names the parent issue and every sub-issue, so the merge closes all of them;
a branch that built one issue closes that issue and never its parent, and work with no issue has no such line.
Keep it when editing a body `compost:implement` already wrote.

Leave a section empty with "None." rather than deleting it, so a reviewer knows it was
considered.

Risk never lists a skipped `compost:review`, whatever the diff's size. Missing review is a gap
step 1 closes before the PR exists, not a risk for its reviewer to accept.
