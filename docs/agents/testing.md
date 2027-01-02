# Tests and gates

## Test convention

pytest, adopted from the existing suite.

- The plugin's Python tests live in `plugin-dev/tests/`, outside what installs. Shared fixtures are in
  `plugin-dev/tests/conftest.py`, which also puts `plugin/scripts/` on the import path. The mods' tests
  stay in `plugin/tests/`, where `claude plugin test` runs them.
- The repo-level scripts (version check, smoke) keep their tests in `scripts/tests/`, collected
  by the root `pytest` run. Eval harnesses live in compost-evals, not here.
- `plugin-dev/fuzz-sample/` is a small app that `compost:fuzz` was tried on, with the fuzzer it led to
  (OLI-688). Its open issues are real and stay unfixed: its fuzzer's tests need them. One test in
  `test_fuzz_skill.py` runs its suite, on Linux only.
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
| Types | `cd plugin-dev && uv run --group dev ty check ../plugin/scripts` | passing |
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
| Stop guard | the Stop hook in `plugin/hooks/hooks.json` | exit 0, or 1 when uv can't start it; blocks only an unattended implement run's wait on the user |
| Red stop | the same hook, in a repo whose `testing.md` says `Red stop: on` | an unattended run with a failing fast gate is sent back, three times in a row at most; `plugin-dev/tests/test_engine.py` drives it in the real Claude Code |
| `compost:setup` | "set up compost" | `docs/agents/*.md` written, including `## Run` in `testing.md` |
| Limits | `uv run plugin/scripts/limits.py report` in a repo with a `testing.md` | what setup would offer and what is settled, nothing changed; `plugin-dev/tests/test_engine.py` has the real Claude Code refused at a lock |
| `compost:spec` | "spec this out" | a parent issue labelled `spec` with Given/When/Then ACs |
| `compost:slice` | "slice this" | sub-issues with ACs, files, and blocking edges |
| `compost:verify` | "verify this" | fresh gate output, AC table, proof rung reached |
| `compost:fuzz` | "fuzz this" | a plan to approve, then a fuzzer in the repo with its proof in `docs/agents/testing.md` |
| `compost:review` | "review this branch" | `/compost:review-changes` findings, worked through |
| `compost:implement` | "implement the spec" | a reviewed, draft-PR-ready branch per issue |
| `compost:implement`, short path | "build OLI-N" | a commit naming the issue, each AC under a test seen red, then verify, review and a draft PR |

## Coverage

Threshold: 100% line coverage, enforced by `fail_under = 100` in `plugin-dev/pyproject.toml`. The repo-level scripts
are not gated; new Python there still aims for 100%. It is a gate, not a target to pad: when reaching it would take
tests that prove nothing, bring the uncovered lines to the user with a proposed exclusion or a
lower threshold. With nobody there to answer (a scheduled or headless run, a worker, or
`compost:implement` unless its short path says the user is there), post the
proposal as a ruling comment on the issue, list it in the PR's Risk section, and continue; the
user decides at `compost:finish`.

Exclusions agreed so far:

- `if __name__ == "__main__":` guards (`exclude_also` in compost's coverage config).
- Lines marked `# pragma: linux-only` (thin.py's orphan reaper, which needs `prctl` and `/proc`), excluded only
  when coverage runs off Linux, by the `linux-only` rule in `plugin-dev/pyproject.toml`. CI runs on Linux and
  covers them (OLI-515).

## Mutation

Tool: thin.py survivors, compost's own. Status: runs from `plugin-dev/` on the sources above it since
OLI-422; last proved on its own code (JoshuaOliphant/claude-plugins#123).

`compost:verify` runs this over the branch's diff and sorts every surviving mutant as unprotected
behavior, equivalent, or excluded. The exclusions above apply to mutants too.

Run: the Python steps in compost's mutation reference
(`plugin/skills/verify/references/mutation.md`) from `plugin-dev/`, with
`--paths ../plugin/scripts` and the plain `pytest` collecting contexts for every module `addopts` covers
(`COVERAGE_CORE=ctrace uv run --group dev python -m pytest -q -p no:cacheprovider --cov-context=test --cov-report= --cov-fail-under=0`;
the C tracer, because 3.14's default `sysmon` core credits each line to the first test only).
Covers `plugin/scripts/` only; the TypeScript hooks and workflows
get only the walk by hand in step 10 of `compost:implement`'s build steps.

Tuning constants are sorted one at a time, not excluded as a
pattern; where a limit has an edge that breaks behavior (0, negative), test the edge.

## Limits

Ready check: on
