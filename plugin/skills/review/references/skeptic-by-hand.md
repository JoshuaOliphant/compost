# Skeptics by hand

When the review workflow can't run and step 1 falls back to spawning `compost:skeptic` agents
yourself, give each skeptic the task sheet the workflow would, and settle its verdict the way
`judge` in `workflows/review-changes.js` does. Every rule the skeptic follows is in its definition,
`agents/skeptic.md`, which points it at the severity rubric in `agents/reviewer.md`; the task
carries only facts.

## The task

One `Label: value` line per fact, with a long value indented below its label, using the labels
the Your task section of `agents/skeptic.md` lists: `Checkout`, `Axis`, `Repo`, `Diff`,
`Read files at` (when the working tree may not be at the head), `Finding`, `Claim`, `Evidence`,
`Failure`, and when they apply `Spec`, `Elsewhere`, `Earlier rulings` and `Changed since`. It
returns `verdict`, `harm`, `introduced`, `severity`, `limit`, `correction`, `outsideSpec` and
`reason`.

## Settling the verdict

- `refute`, or `uphold` with `harm: none`: refuted.
- `unsure`: survives as a minor, marked unsure.
- `uphold` with `introduced: false` at a line the diff didn't change: pre-existing.
- Otherwise it survives at the skeptic's severity, never above the reviewer's. A drop of more than
  one step stands only when `limit` cites a path with an extension and a line (`app/cli.py:40`);
  without one, lower it one step.
- Keep the `correction`. A Spec finding with `outsideSpec` moves to the Standards list.
