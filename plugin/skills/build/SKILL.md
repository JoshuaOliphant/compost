---
name: build
description: Implements one unblocked issue in a worktree and fits its tests into the suite that already exists. Use when the user says "build #12", "work on this issue", "pick up the next ticket", "fix this and add tests", or "write the tests for this change", or when compost:implement hands over an issue.
license: MIT
---

# Build

Take one unblocked issue from the tracker to a committed change whose acceptance criteria are
each proven by a test. The tests go into the suite that is already there. The usual failure is a
fresh test file per feature, with its own fixtures, its own mocks, and cases that re-prove what a
neighbouring test already proves. A second suite growing beside the first costs more upkeep and
makes behavior harder to find. What this skill keeps from test-driven development is one property:
no test counts until you have seen it fail for the right reason.

## Steps

1. **Read the issue.** Find the tracker in `docs/agents/issue-tracker.md`. If that file is
   missing, run `compost:setup` now, then continue; a GitHub one without the fork check takes it
   from [setup's GitHub reference](../setup/references/issue-tracker-github.md). Read the acceptance criteria (AC-N), the Files
   and Interfaces blocks, and the "Blocked by" links. Confirm every blocker is done, as
   `compost:implement` step 2 defines it: closed, or ticked on the parent's checklist. A blocker
   that is reviewed and landed on the feature branch you start from is done even while its issue
   stays open until the PR merges. If one is not done, pick another issue or report the block. Read `CONTEXT.md` and any ADR in `docs/adr/`
   that touches the area, so names in code and tests match the domain's words. When the issue
   touches a package, SDK, CLI, or service you did not write, read its current docs for the
   installed version before writing code against it ([read the docs](../../canon/read-the-docs.md)).
   If `docs/agents/observability.md` is missing, run `compost:setup`'s observability step now.

2. **Isolate the work.** Check for existing isolation before creating anything:

   ```bash
   git_dir=$(cd "$(git rev-parse --git-dir)" && pwd -P)
   common_dir=$(cd "$(git rev-parse --git-common-dir)" && pwd -P)
   git rev-parse --show-superproject-working-tree   # prints a path only inside a submodule
   ```

   If `git_dir` differs from `common_dir` and you are not in a submodule, you are already in a
   worktree: work there. Otherwise create one without asking, branched from the current HEAD:
   `git worktree add .worktrees/<issue>-<slug> -b <issue>-<slug> HEAD` after
   `git check-ignore -q .worktrees/` confirms the directory is ignored. When HEAD is the default
   branch, run `git fetch origin` first. If it has commits origin lacks
   (`git rev-list --count origin/<default>..HEAD` is not 0, whether ahead or diverged), branch from
   `origin/<default>` instead of HEAD, leave the local branch and its unpushed commits alone, and
   post a ruling on the issue. Otherwise `git merge --ff-only origin/<default>` and branch from HEAD;
   when uncommitted changes block that merge, branch from `origin/<default>` and rule on it too.
   The harness's worktree tool (such as `EnterWorktree`) branches from the default branch, not
   from HEAD, so a feature branch's earlier work would be missing; use it only to enter a worktree
   you created this way. Install
   dependencies with the project's own tool and run the suite once for a baseline. A red baseline
   makes every later failure ambiguous, and it is pre-existing by definition: file an issue for
   each failing test, fix one in its own `fix:` commit only if it blocks a gate, and post a ruling
   on this issue saying which failures you are carrying.

3. **Survey the suite before writing any test.** Find what exists to build on, in the stack's own
   idiom (`docs/agents/testing.md` names the runner):
   - fixtures, factories, and builders: `conftest.py` and `tests/factories*` in Python, shared
     `testutil`/`helpers_test.go` packages in Go, `beforeEach` and `test-utils` in JS/TS, a
     `tests/common` module in Rust, `@BeforeEach` and `testFixtures` in JUnit
   - case tables: `mark.parametrize` in Python, `[]struct{...}` tables with `t.Run` in Go,
     `test.each`/`it.each` in JS/TS, `#[rstest]` cases in Rust, `@ParameterizedTest` in JUnit
   - the tests that already exercise the code you will change: grep for its symbols
   - how tests are named, grouped, and split across files

   Write a placement map with one line per AC: the file and test it lands in, and the fixtures
   it uses. Once the tests exist, post it on the issue as the AC table (a comment, made the way
   `docs/agents/issue-tracker.md` says), in the `| AC | Test |`
   shape `compost:verify` step 1 shows, one row per AC-N with its test node id. That one comment
   is the issue's AC table from then on: `compost:verify` edits it rather than posting another.

4. **Place each acceptance criterion.** Ask Jev first, even when the placement looks obvious: it
   answers in a second for a fraction of a cent, and its `covered` score is what tells a test to
   extend from one to add beside. Run `find-test` with one `criteria=` per criterion:

   ```bash
   uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py find-test repo=. criteria='AC-2: Given ..., When ..., Then ...'
   ```

   `extend` names the test that already covers the criterion; `add-beside` names the one to write
   next to ([jev](references/jev.md) has the full output). Read the named test before you act on
   it. Jev's test tools read tests in Python, JS/TS, Go, Rust, and JUnit-style Java and Kotlin.
   When the suite is
   in another language, skip find-test here and duplicate-test in step 11, say so in one line
   ("Jev test tools skipped: <language> suite"), and place each criterion from your survey.
   Exit 3 means Jev is unavailable, and exit 2 with `no tests found` means it cannot read this
   suite: in both cases place it from your survey, and say so in your report.
   Either way, take the first of these that fits:
   1. Change the expectation in a test that already covers the behavior.
   2. Add a case to an existing case table.
   3. Write a test in the existing file, on existing fixtures. Extend a fixture or factory with a
      parameter before writing another.
   4. Add a fixture only when nothing fits, and put it beside the ones it resembles.

   When the language runs examples in documentation as tests (Python's `doctest`, Rust's doc
   tests, Elixir's `doctest`, Go's `Example` functions), use them for a criterion that is a pure
   input-to-output example on a public function: write it as an example in that function's
   docstring, ahead of option 3. The example then documents the contract and fails the suite
   when the code drifts from it. If the suite does not collect them yet (pytest needs
   `--doctest-modules`), wire that in once, in its own commit. An example that needs fixtures,
   mocks, or more than a line or two of setup is a test in the wrong place; it belongs in the
   suite, and so do edge-case tables.

   For logic with a rule rather than a list of cases, add a property test (Hypothesis,
   fast-check, proptest) beside the examples: round-trip for parse and serialize, an invariant
   that holds for every input, an idempotent operation applied twice, or equivalence with a
   naive version that is obviously right. For a rewrite that must keep behavior, write a
   differential test with the old code as the oracle. Both find edge cases you did not think of,
   since you did not write the inputs.

   A test that duplicates a fixture, or re-covers behavior another test already covers, is a
   defect. Fix it the way you would fix a bug. When the change makes an existing test obsolete,
   fold what it still proves into a table and delete it. Give each case an id that names the
   behavior, such as `id="expired-at-exact-instant"` in pytest, a `t.Run` name in Go (mapped as
   `TestX/case`), `@ParameterizedTest(name = ...)` in JUnit, or a named `#[case]` in rstest, so
   `compost:verify` can map AC-N to a node id.
   See [fitting a test in](references/fitting-a-test-in.md) for a worked before and after.

5. **Name the break before writing the test body.** Say which production change would make the
   test fail. If you cannot name one, the test checks nothing observable: redesign it around a
   behavior. If only a deliberate decision could fail it (a constant's value, exact wording,
   private structure), it is a change detector: test the behavior that depends on the decision.
   Derive the expected value without the code under test, from the spec, a literal, or a worked
   example. An expectation built with the code's own helpers passes no matter what the code does.
   Test your code's contract at its [seams](../../canon/seams.md), not the framework's mechanics.

6. **Mock only at system boundaries, through injection.** Sort each dependency with
   [deepen's dependency categories](../deepen/references/dependency-categories.md): mock only
   remote-but-owned and truly external ones (a service across the network, a third-party API,
   time, randomness). Local-substitutable ones, such as a database or the filesystem, run for
   real or with a local stand-in (a temp dir, an in-memory database). Pass mocks in as parameters
   or fixtures rather than patching a module path. Never mock your own modules or internal
   collaborators.
   A mock earns no assertions of its own; assert on the real component's result. A fake response
   mirrors the whole real structure, not only the fields this test reads, and takes what it
   returns, raises, or writes from an independent source (a recorded response, the dependency's
   docs or types, a contract test), never from what the code under test expects: a mock that
   does what the real dependency never would passes against behaviour that doesn't exist. A method that only
   tests call belongs in test utilities, not in the production class. See
   [boundary discipline](../../canon/boundary-discipline.md).

7. **See every new or changed test fail for the right reason.** Whether you write the test or
   the code first is your call; write the code by the first rung of the
   [smallest change](references/smallest-change.md) that works. Before the change counts, each new or changed test must have run
   red against code without the change, failing on its assertion with the message you expected.
   An import error, a typo, or a fixture that rejects a keyword argument is the wrong reason; fix
   the test and run it again. A loosened assertion must pass a valid alternative result and still
   fail the old bad one. If you wrote the code first, undo the production edit in the
   working tree, run the test, watch it fail, and reapply. When a failing test is impractical
   (a rendering detail, a race, a service that cannot be faked), say why in an issue comment and
   run the closest executable check instead: the smoke command `docs/agents/testing.md` records
   under `## Run` first, then a script against the real code or the bundled `/run` driving the
   app. Record its output.

8. **Refactor inside the change.** Leave the code you touched clean. Replace rather than
   deprecate: no compatibility shims, no `_old` or `_legacy` twins, no flag keeping the previous
   path alive. The old path and its callers go in the same commit. Wide mechanical renames that
   cannot land at once belong to `compost:slice` as an
   [expand-contract](../../canon/expand-contract.md) sequence, not to a shim here.
   When the change adds an outcome or a state that other code reads, give it a type where it is
   decided (an enum, a dataclass or a union), not a string each reader parses again
   ([boundary discipline](../../canon/boundary-discipline.md)).

9. **Instrument new boundaries.** When `docs/agents/observability.md` records a stack and the
   change adds a boundary (a request handler, an external call, a job or queue consumer, an agent
   tool), give it a span or metric in the instrumentation module that file names, beside the
   instruments already there. Name it in the domain's words and attach the attributes a later
   diagnosis would filter on, such as the ids the operation acts on; never a secret or personal
   data. `compost:verify` cites this telemetry as live proof the path ran
   ([read the running system](../../canon/read-the-running-system.md)). With no stack recorded,
   skip this step.

10. **Mutate the code in your head.** For each realistic mutation, name the test that fails:
    - a wrong constant, argument, or comparison (`>` for `>=`)
    - wiring: an argument dropped or swapped, a stdout/stderr hookup, the wrong signal sent
    - the wrong branch taken
    - a missing state change or side effect
    - an empty or default return
    - missing validation for zero, empty, None, unauthorized, or malformed input

    A mutant that fails to build is not a kill: rewrite it so it compiles. A mutation that nothing
    catches is an unprotected behavior. Close it with a case in an existing table or test,
    following step 4 again. When `docs/agents/testing.md` records a mutation tool, run it on the
    diff after the walk to catch what you missed
    ([mutation testing](../verify/references/mutation.md)); `compost:verify` runs it again on the
    finished branch.

11. **Commit with the issue number.** Before committing, ask Jev whether a new or changed test
    re-covers an existing one, even when you added a single test: run
    `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py duplicate-test repo=. base=<the SHA the branch started from>`
    ([jev](references/jev.md)), and
    fold every `fold into <test>` into that test as step 4 says. Jev collects test functions, not
    doctests, and on a suite it cannot read it returns `"tests": []` with exit 0. On exit 3, when
    a new test is missing from its `tests`, or when step 4 skipped the Jev test tools for this
    suite's language: compare each new test against its neighbours in the file yourself, and say
    so in your report. When
    `docs/agents/testing.md` records mutation testing for Python, also make each new test earn its place by
    mutation: collect per-test coverage and run `thin.py matrix --tests <new node ids>`, then
    `thin.py verdict`, as `compost:thin` does. A new test the verdict calls redundant or
    kills-nothing gets step 5 of that skill, a break by hand, and folds into its subsumer when
    the break confirms it. Run the full
    suite. A failing test outside the change gets run on the base SHA first. Red there, it is
    pre-existing: handle it as a red baseline in step 2. Green there, your change broke it: hand
    it to `compost:diagnose`. Commit with a
    conventional message that names the issue, such as
    `feat(auth): expire tokens at their expiry instant (#42)`. The issue closes when its PR
    merges, not at commit, and it is not ready for a PR until `compost:verify` and then
    `compost:review` have run on it, whatever its size; review gives a small diff a light path,
    never a skip. Tick this issue's own AC boxes; the parent's checklist is not yours to
    tick. Post any ruling you made on the way as an issue comment: what, why, and the cost if
    wrong.

## Next moves

- `compost:verify` when every AC has a test you have seen fail and the suite is green.
- `compost:diagnose` when a test fails for a reason you cannot explain, or a test outside the
  change passes on the base SHA and fails on yours.
- `compost:deepen` when a test cannot be placed because the interface has no usable seam.
- `compost:slice` when the issue turns out to hold more than one tracer bullet.
