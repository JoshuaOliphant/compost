# Review by hand

When the review workflow can't run (the Workflow tool is unavailable, as inside a subagent, or the
system denies its call), step 1 runs the same review by hand. Tell every agent you spawn to cd
into `dir` (step 1's `git rev-parse --show-toplevel`) first, since it may start in another checkout.

1. Rate each changed file's structural risk yourself, on the 0 to 4 scale in the Structural risk
   section of `agents/scope.md` (structural at 3 or more), and rank the files by it. From the guide
   (step 2), set the skipped files and decide each check's trigger as the Skipped files and Checks
   sections of `agents/scope.md` say: the reviewers answer only the checks you mark triggered.
2. Spawn two `compost:reviewer` agents in one message, one per axis, each with a task sheet: one
   `Label: value` line per fact, using the labels in the Your task section of `agents/reviewer.md`.
   Take the guide from the `guide` field of
   `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/review_diff/scope.py --dir <checkout> --base <base> --head <head>`,
   which merges the base's `REVIEW.md` over [the starter](../../setup/references/review-md.md) the
   way the workflow does; read the standards sources at the base (`git show <base>:<path>`); `Repo` as the owner/name in `git remote get-url origin`;
   `Skipped files` and `Triggered checks` (each with why) from step 1. The rules
   that go with each label are already in the reviewer's definition. When they return, drop what
   they raise in `Skipped files`, and cut minors past `Minor cap`, Standards' first.
3. When the diff meets the light criteria in step 1, spawn one reviewer on both axes instead, with
   `Axes: Standards, Spec` and `Light review: yes`, and split its findings by axis before the
   skeptic pass.
4. Check each `elsewhere` entry by the rule in [elsewhere criteria](elsewhere.md) before you count
   it.
5. Run one skeptic pass: `compost:skeptic` agents, run per [skeptics by hand](skeptic-by-hand.md),
   over every blocker and major.

The skeptic pass and the harness code review in step 1 are part of the review, not extras to drop
on this path. A by-hand reviewer whose `checked` cites no `file:line`, skips an AC-N, or has no entry naming a
triggered check has not reviewed either: run it again with its prompt naming what it left out.
