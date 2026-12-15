# Tests and gates

## Test convention

pytest, adopted from the existing suite.

- The plugin's Python tests live in `plugin-dev/tests/`, outside what installs. Shared fixtures are in
  `plugin-dev/tests/conftest.py`, which also puts `plugin/scripts/` on the import path. The mods' tests
  stay in `plugin/tests/`, where `claude plugin test` runs them.
- The repo-level scripts (version check, smoke) keep their tests in `scripts/tests/`, collected
  by the root `pytest` run. Eval harnesses live in compost-evals, not here.
- Each acceptance criterion AC-N maps to a test node id or parametrize id, recorded in the
  issue's AC table.
- BDD feature files: no.

## Gates

`compost:verify` runs these in order and stops at the first failure. CI runs all of them.

| Gate | Command | Status |
|---|---|---|
| Coverage | `cd plugin-dev && uv run --group dev pytest` | passing |
| Repo tests | `uv run --group dev pytest -q` (version check, smoke script) | passing |
| Lint | `uv run --group dev ruff check .` | passing |
| Format | `uv run --group dev ruff format --check .` | passing |
| NOTICE | `uvx compostskills@0.2.0 --manifest plugin/pile.toml notice --check` | passing |

Held-back tests: `uv run --project plugin-dev --group dev pytest --no-cov -p no:cacheprovider {tests}`. This runs
the given plugin test files from the repo root without the coverage threshold. Eval cases use it to judge an
attempt's code against the held-back tests alone.

The live Jev evals (`pytest -m jev`, from `plugin-dev/`) are not a gate: they need a TypeSafe key (or an
Ollaya server, though their floors were set on Jev) and the private compost-evals checkout. They read the key
from `CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY`, as the plugin's scripts do:
`CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY=<key> uv run pytest -m jev`.

## Run

Smoke command: `scripts/smoke`, passing (under a minute on haiku). What it runs and its options are
in its docstring and `scripts/smoke --help`.

| Feature | How to reach it | Expected result |
|---|---|---|
| Install | `scripts/smoke`, or `claude plugin install compost@compost` | `claude plugin list --json` shows `compost@compost` enabled, no `errors` |
| Skill loading | `claude -p "Load the compost:verify skill"` (the smoke turn) | a `Skill` tool_use for `compost:verify`, then a clean `result` |
| Stop guard | the Stop hook in `plugin/hooks/hooks.json` | exit 0 always; blocks only an unattended implement run's wait on the user |
| `compost:setup` | "set up compost" | `docs/agents/*.md` written, including `## Run` in `testing.md` |
| `compost:spec` | "spec this out" | a parent issue labelled `spec` with Given/When/Then ACs |
| `compost:slice` | "slice this" | sub-issues with ACs, files, and blocking edges |
| `compost:build` | "build OLI-N" | a commit naming the issue, each AC under a test seen red |
| `compost:verify` | "verify this" | fresh gate output, AC table, proof rung reached |
| `compost:review` | "review this branch" | `/compost:review-changes` findings, worked through |
| `compost:implement` | "implement the spec" | a reviewed, draft-PR-ready branch per issue |

## Coverage

Threshold: 100% line coverage, enforced by `fail_under = 100` in `plugin-dev/pyproject.toml`. The repo-level scripts
are not gated; new Python there still aims for 100%. It is a gate, not a target to pad: when reaching it would take
tests that prove nothing, bring the uncovered lines to the user with a proposed exclusion or a
lower threshold. When running unattended, under `compost:implement`, or as a worker, post the
proposal as a ruling comment on the issue, list it in the PR's Risk section, and continue; the
user decides at `compost:finish`.

Exclusions agreed so far:

- `if __name__ == "__main__":` guards (`exclude_also` in compost's coverage config).

## Mutation

Tool: thin.py survivors, compost's own. Status: works only through a driver from `plugin-dev/` until
OLI-422 lands (see Run below); last proved on this tool's own branch
(JoshuaOliphant/claude-plugins#123): 219 mutants on 134 changed lines of `scripts/thin.py`, 184 killed, 11 survived, 1 timeout,
23 crashed, 348s.

`compost:verify` runs this over the branch's diff and sorts every surviving mutant as unprotected
behavior, equivalent, or excluded. The exclusions above apply to mutants too.

Run: the Python steps in compost's mutation reference
(`plugin/skills/verify/references/mutation.md`) from `plugin-dev/`, with
`--paths ../plugin/scripts` and the plain `pytest` collecting contexts for every module `addopts` covers
(`uv run --group dev python -m pytest -q -p no:cacheprovider --cov-context=test --cov-report= --cov-fail-under=0`).
Covers `plugin/scripts/` only; the TypeScript hooks and workflows
get only `compost:build`'s walk by hand.
`thin.py survivors` reads the diff with `git diff --relative`, which drops paths outside `plugin-dev/`,
so until it takes sources above its directory, run it from a driver that supplies the changed lines of
`../plugin/scripts` (OLI-422 tracks the fix).

Sorted on JoshuaOliphant/claude-plugins#123: the 11 survivors are equivalent. `workers` 1 to 2 on the baseline's single job;
`strays[0]` to `[-1]` and `- named` to `^`, as on cb0b2ef; `len(new) > 1` to `!= 1`, since a hunk
range has one or two parts; `k != "args"` to `>` or `is not`, and `==` to `is` on "survivors", which
string ordering and interning keep the same; `is TIMED_OUT` to `==`, since TimedOut has no `__eq__`;
stderr's `flush`, and the JSON `indent`. Tuning constants are sorted one at a time, not excluded as a
pattern; where a limit has an edge that breaks behavior (0, negative), test the edge.
