# Test convention and gates

## Detection ladder

Run top to bottom and stop at the first rung that matches. Only the last one asks.

1. **Adopt the pattern in use.** Match the style already there exactly:
   - pytest-bdd: `pytest-bdd` in the dependencies, or `*.feature` files with step modules.
   - plain pytest: `test_*.py` or `*_test.py` under `tests/`.
   - unittest, vitest or jest (`*.test.ts`, `*.spec.ts`), go test (`*_test.go`), RSpec
     (`*_spec.rb`), and so on.
2. **No tests yet, clear stack: take the idiomatic default** and say so in the file:
   - Python (`pyproject.toml`): pytest, with pytest-bdd as the BDD layer for the acceptance
     criteria.
   - JavaScript or TypeScript (`package.json`): whichever of vitest or jest is already a
     dependency, else vitest.
   - Go: `testing`, with godog only if the project already signals BDD.
   - Ruby: RSpec.
3. **Greenfield with no clear stack: ask,** recommending the idiomatic default for the language the
   user names.

## Finding the gates

Treat what CI runs as the definition of green, then add what the repo exposes locally:

- The test suite: `uv run pytest -q`, `npm test`, `go test ./...`.
- Coverage: `uv run pytest --cov --cov-report=term-missing --cov-fail-under=<n>`, or the
  stack's equivalent. Use the threshold the project already sets (`fail_under` in
  `[tool.coverage.report]`, a jest or vitest `coverageThreshold`); with none, record 100% line
  coverage. If the coverage tool isn't installed, add it as a dev dependency with the project's
  package manager (`uv add --dev pytest-cov`).
- Linters and formatters: ruff, eslint, `prettier --check`, gofmt.
- Type checkers: ty, mypy, `tsc --noEmit`.
- Task runners: `make check`, `just check`, package scripts, `scripts/*verify*`.
- `pre-commit run --all-files` when `.pre-commit-config.yaml` exists.
- Mutation testing, scoped to the branch's diff: the tool the repo already configures, else the
  stack's default in [mutation testing](../../verify/references/mutation.md), added as a dev
  dependency with its config committed once the user agrees. Prove it on the last commit that
  changed source the tool mutates (`git log -1 --format=%H -- <source paths>`), with that
  commit's parent as the base: it should report mutants run on that commit's lines. With no such
  commit, record it as working once its baseline passes. It is not a row in the gates
  table, because a run with survivors still needs sorting rather than a red or green.

Run each once before recording it. A gate that fails or can't start is recorded as broken, with
its first error, so the next skill knows the repo isn't green before it starts.

Once the Gates table is written, with Time and Speed left empty, time the gates:

```bash
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/fast_gates.py time
```

It runs every gate once and fills the table's Time and Speed columns. A gate is `fast` when, taken in
the table's order, its time fits in what is left of two minutes; one that doesn't fit is `slow`, and
the gates after it are still considered. The fast gates are what the red stop runs when an unattended
run tries to stop, so order the table with the quick, telling gates first. The user can change a mark by
hand: a rerun keeps it, and emptying the cell hands the mark back to the timing. The comment under the
table is how the script knows its own marks, so leave it there. A gate that failed gets no time and no
mark. `fast_gates.py run` runs the fast gates by hand and lists what failed.

## Finding the smoke command

The smoke command is how `compost:verify` and `compost:implement` reach the "reproduced live" rung
without working out the boot again each run. It boots the app, drives one real flow a user
would, and exits non-zero on any failure, in a few minutes at most. Run top to bottom and stop at
the first rung that matches.

1. **Adopt one in use:** a `scripts/smoke*` or `scripts/e2e*`, a `smoke` or `e2e` target in the
   `Makefile`, `justfile`, or package scripts, an end-to-end suite (Playwright, Cypress), or a
   repo-local skill under `.claude/skills/` that boots and drives the app.
2. **Write one** for what the repo ships, as `scripts/smoke`, and commit it with the rest of
   setup:
   - a CLI: run its main command on a small fixture and check the output;
   - a server: start it, wait for its health check, call one real endpoint, check the response,
     stop it;
   - a web UI: start it and drive one flow with Playwright;
   - a library: import it in a fresh environment and call the entry point the README shows;
   - a Claude Code plugin: install it from the working tree into a throwaway
     `CLAUDE_CONFIG_DIR`, check `claude plugin list --json` shows it enabled without errors,
     then run one cheap `claude -p` turn and check its stream-json (compost's own
     `scripts/smoke` does this).

   Ask first only when the flow needs a credential or a service the repo doesn't already use.
3. **Nothing to run** (docs, data, or configuration only): record `none` with the reason.

Then write the feature map from the README, the CLI's help, the routes, or the skills: one row
per user-facing feature, with how a user reaches it (a command, URL, or UI path) and what they see
when it works. Keep it to the features a change is likely to touch, ten rows at most.

Run the smoke command once. Record it as passing, or as broken with its first error.

## Finding the e2e tool

The e2e tool drives the running app the way a user does. Take the first rung that matches:

1. **Adopt the tool in use:** `@playwright/test` in `package.json` or a `playwright.config.*`,
   `pytest-playwright` in the Python dependencies, Cypress with a `cypress.config.*`. Record where
   its tests live and the directory its screenshot comparisons keep baselines in, if any.
2. **None installed, and the repo renders pages or components** (a web framework, server templates,
   a frontend package): record Playwright in the stack's flavour, `pytest-playwright` for a Python
   repo and `@playwright/test` for a JavaScript or TypeScript one, with the test location its
   convention uses (`tests/e2e/`, `e2e/`) and `Baselines: none`. Don't install it: the first
   frontend issue `compost:slice` cuts adds it.
3. **Nothing rendered:** `Tool: none`.

For the start command, take the one the repo already uses to serve the app: a package script
(`npm run dev`), a Procfile or task-runner target, or the README's.

## Template for docs/agents/testing.md

````markdown
# Tests and gates

## Test convention

<name>, <adopted from the existing suite | defaulted for the stack | chosen>.

- Tests live in <path>; shared fixtures in <conftest.py, factories module, helpers>.
- Each acceptance criterion AC-N maps to a test node id or parametrize id, recorded in the
  issue's AC table<; BDD scenarios are also tagged `@ac-N`>.
- BDD feature files: <yes, under tests/bdd/features/ | no>.

## Gates

`compost:verify` runs these in order and stops at the first failure, whatever their speed. A red stop
runs only the fast ones.

| Gate | Command | Status | Time | Speed |
|---|---|---|---|---|
| Suite | `uv run pytest -q` | passing | | |
| Coverage | `uv run pytest --cov --cov-report=term-missing --cov-fail-under=100` | passing | | |
| Lint | `uv run ruff check .` | passing | | |
| Format | `uv run ruff format --check .` | passing | | |
| Types | `uv run ty check` | broken: <first error> | | |

Setup: <`uv sync --group dev` | `npm ci` | none>, what a fresh clone runs before its gates.
Held-back tests: <`uv run pytest --no-cov {tests}` | none>, the suite run over just the files in `{tests}`, with no coverage threshold.

## Run

Smoke command: `<scripts/smoke | make smoke | none>`, <passing | broken: <first error> | none: <why>>.
It boots <the app>, drives <the flow>, and exits non-zero on any failure. `compost:verify` and
`compost:implement` run it for the "reproduced live" rung, and fall back to `/run` only when this
says `none`.

Doctor: `<command | none: <why>>`, read-only, run before the smoke command: the port it will use is
free (no stale or other session's server holds it) and the build it will start is this checkout's.
Evidence: `<a path outside the worktree, such as /tmp/<repo>-evidence>`, where screenshots,
transcripts and responses go. Teardown removes instances and scratch state, never this.

| Feature | How to reach it | Expected result |
|---|---|---|
| <feature> | <command, URL, or UI path> | <what the user sees when it works> |

## Coverage

Threshold: <n>% line coverage. It is a gate, not a target to pad: when reaching it would take tests
that prove nothing, bring the uncovered lines to the user with a proposed exclusion or a lower
threshold. With nobody there to answer (a scheduled or headless run, a worker, or
`compost:implement` unless its short path says the user is there), post the proposal
as a ruling comment on the issue, list it in the PR's Risk section, and continue; the user
decides at `compost:finish`.

Exclusions agreed so far:

- <path or pattern>: <why>

## Mutation

Tool: <thin.py survivors | cosmic-ray | mutmut | StrykerJS | cargo-mutants | ... | none>, <adopted | added>.
Status: <working, last proved on <sha> | broken: <first error>>.

`compost:verify` runs this over the branch's diff and sorts every surviving mutant as
unprotected behavior, equivalent, or excluded. The exclusions above apply to mutants too.

Run: the <tool> steps in compost's mutation reference, from `<directory>`, through
`<uv run | npx | cargo>`, with config `<path>`. Covers `<paths>`; other code gets
only the walk by hand in step 10 of `compost:implement`'s build steps.

## E2E

- Tool: <@playwright/test | pytest-playwright | cypress | ... | none>
- Tests: <path or glob>
- Start app: <command>
- Baselines: <path | none>
````

The Setup line names, in backticks, what a fresh clone runs before its gates can pass (installing
dependencies, a build step); eval cases run it in every throwaway clone. Write `none` when the gate
commands install what they need themselves, as `uv run` does.

The Held-back tests line matters for eval cases in a repo whose gates need a change's own tests (a
coverage threshold). An attempt there is scored twice: as it stands, with its own tests, against
every gate; then without its tests, against the held-back tests alone, run by this command with
their paths, relative to the repo root, in place of `{tests}`. Write `none` when the gates don't
depend on a change's own tests; the attempt is then scored once, with the held-back tests in place
of its own.

Delete rows for gates the repo doesn't have. With nothing to run, keep `## Run` with its `none`
line and no feature map, so the next run of setup knows it was decided. Keep the Exclusions list, empty at first, so later
agreements have a place to go. With no mutation tool, keep the section with `Tool: none` so
`compost:verify` and `compost:implement` know to walk the mutations by hand. With no e2e tool, keep the
E2E entry with `Tool: none`.
