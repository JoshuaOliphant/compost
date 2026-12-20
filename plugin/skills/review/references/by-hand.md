# Review by hand

When the review workflow can't run (the Workflow tool is unavailable, as inside a subagent, or the
system denies its call), step 1 runs the same review by hand. Tell every agent you spawn to cd
into `dir` (step 1's `git rev-parse --show-toplevel`) first, since it may start in another checkout.

1. Rate each changed file's structural risk yourself, on the 0 to 4 scale in the Structural risk
   section of `agents/scope.md` (structural at 3 or more), and rank the files by it.
2. Spawn two `compost:reviewer` agents in one message, one per axis. Give each a task sheet with the
   labels in the Your task section of `agents/reviewer.md`, among them the ranked files and the review guide: the base's `REVIEW.md` and standards, read with `git show <base>:<path>`, else
   the defaults in [the starter](../../setup/references/review-md.md). Tell each to return `checked`
   as step 1 describes, to drop what they raise in files the guide skips, and to cut minors past its
   cap. Tell the Spec reviewer which repo the diff is in (the owner/name in
   `git remote get-url origin`).
3. When the diff meets the light criteria in step 1, spawn one agent on both axes instead, told to
   tag each finding with its axis and return `checked` per axis, and split its findings by axis
   before the skeptic pass.
4. Check each `elsewhere` entry by the rule in [elsewhere criteria](elsewhere.md) before you count
   it.
5. Run one skeptic pass: `compost:skeptic` agents, run per [skeptics by hand](skeptic-by-hand.md),
   over every blocker and major.

The skeptic pass and the harness code review in step 1 are part of the review, not extras to drop
on this path. A by-hand reviewer whose `checked` cites no `file:line`, or skips an AC-N, has not
reviewed either: run it again with its prompt naming what it left out.
