# Instruments for experiments on compost itself

Read this only when the subject under test is the compost plugin. compost's eval harnesses and
cases live in compost-evals, a private repo kept apart because its cases come from real projects
and sessions; compost carries no harnesses of its own.

- `claude plugin eval` cases in compost-evals `evals/plugin-eval/`, run with
  `scripts/run-plugin-eval.sh <checkout> <ref> [model]` (does a skill fire, does its output beat
  the no-plugin arm).
- `evals/review-recall/run.sh` and `score.py` (does `/compost:review-changes` catch known bugs),
  and its skeptic replay, `replay/run.py` and `replay/bars.py` (the reviewer's output held fixed,
  only the skeptics rerun).
- The Jev evals, `pytest -m jev` from `plugin-dev/` (labeled cases per tool).
- A new `evals/<name>/` harness in compost-evals when none of these fits.

Preregistrations go next to the results, at
`evals/<harness>/results/<date>-<slug>/prereg.toml` in compost-evals.
