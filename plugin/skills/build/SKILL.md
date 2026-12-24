---
name: build
description: 'Implements one unblocked issue in a worktree and fits its tests into the suite that already exists. Use when the user says "build #12", "work on this issue", "pick up the next ticket", "fix this and add tests", or "write the tests for this change", or when compost:implement hands over an issue.'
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

1. **Read the issue.** Find the tracker in `docs/agents/issue-tracker.md`. If that file is missing,
   run `compost:setup` now, then continue; a GitHub one without the fork check takes it from
   [setup's GitHub reference](../setup/references/issue-tracker-github.md). Read the acceptance
   criteria (AC-N), the Files and Interfaces blocks, and the "Blocked by" links. A blocker is done
   when it is closed or ticked on the parent's checklist (as `compost:implement` step 2 defines it),
   or reviewed and landed on the feature branch you start from; if one is not, pick another issue
   or report the block. Read `CONTEXT.md` and any ADR in `docs/adr/` that touches the area, so names
   in code and tests match the domain's words. When the issue touches a package, SDK, CLI, or
   service you did not write, read its current docs for the installed version first
   ([read the docs](../../canon/read-the-docs.md)). If `docs/agents/observability.md` is missing,
   run `compost:setup`'s observability step now.

2. **Isolate the work.** If you are already in a linked worktree (not the main checkout or a
   submodule), work there. Otherwise create one without asking, branched from the current HEAD:
   `git worktree add .worktrees/<issue>-<slug> -b <issue>-<slug> HEAD`, once
   `git check-ignore -q .worktrees/` confirms the directory is ignored. When HEAD is the default
   branch, run `git fetch origin` first. If it has commits origin lacks
   (`git rev-list --count origin/<default>..HEAD` is not 0, whether ahead or diverged), branch from
   `origin/<default>` instead of HEAD, leave the local branch and its unpushed commits alone, and
   post a ruling on the issue. Otherwise `git merge --ff-only origin/<default>` and branch from
   HEAD; when uncommitted changes block that merge, branch from `origin/<default>` and rule on it
   too. The harness's worktree tool (such as `EnterWorktree`) branches from the default branch, not
   from HEAD, so a feature branch's earlier work would be missing; use it only to enter a worktree
   you created this way.

   Install dependencies with the project's own tool and run the suite once for a baseline, with
   the command `docs/agents/testing.md` records. A test that is already red is pre-existing: file
   an issue for it, fix it in its own `fix:` commit only if it blocks a gate, and post a ruling on
   this issue saying which failures you are carrying.

3. **Survey the suite before writing any test.** Find the fixtures, factories, case tables and
   naming the suite already has, and the tests that exercise the code you will change. Decide per AC
   which file and test it lands in and which fixtures it uses. Once the tests exist, post that on the
   issue as the AC table (a comment, made the way `docs/agents/issue-tracker.md` says), in the
   `| AC | Test |` shape `compost:verify` step 1 shows, one row per AC-N with its test node id. That
   one comment is the issue's AC table from then on: `compost:verify` edits it rather than posting
   another.

4. **Place each acceptance criterion.** Ask Jev first, even when the placement looks obvious: it
   answers in a second for a fraction of a cent, and its `covered` score is what tells a test to
   extend from one to add beside. Run `find-test` with one `criteria=` per criterion:

   ```bash
   uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py find-test repo=. criteria='AC-2: Given ..., When ..., Then ...'
   ```

   `extend` names the test that already covers the criterion; `add-beside` names the one to write
   next to. Read the named test before you act on it. [Jev](references/jev.md) has the full output
   and the languages it reads. For a suite in another language, skip find-test here and
   duplicate-test in step 11 and say so in one line. On exit 3 (Jev is unavailable) or exit 2 with
   `no tests found`, place the criterion from your survey and say so in your report.
   Either way, take the first of these that fits:
   1. Change the expectation in a test that already covers the behavior.
   2. Add a case to an existing case table.
   3. Write a test in the existing file, on existing fixtures. Extend a fixture or factory with a
      parameter before writing another.
   4. Add a fixture only when nothing fits, and put it beside the ones it resembles.

   Ahead of option 3, a pure input-to-output example on a public function goes in that function's
   docstring when the language runs examples as tests (wire their collection in once, in its own
   commit, if the suite lacks it); one that needs setup, and any edge-case table, stays in the
   suite. Logic with a rule rather than a list of cases gets a property test beside the examples,
   even when its criterion reads as one example: a round-trip, an invariant, an idempotent
   operation applied twice, or equivalence with a naive version that is obviously right. A rewrite
   that must keep behavior gets a differential test with the old code as the oracle.

   A test that duplicates a fixture, or re-covers behavior another test already covers, is a defect:
   fix it. When the change makes an existing test obsolete, fold what it still proves into a table
   and delete it. Give each case an id that names the behavior, such as
   `id="expired-at-exact-instant"` in pytest or a `t.Run` name in Go (mapped as `TestX/case`), so
   `compost:verify` can map AC-N to a node id. See
   [fitting a test in](references/fitting-a-test-in.md) for a worked before and after.

5. **Name the break each test catches.** Say which production change would make the test fail. If
   you cannot name one, or only a deliberate decision could fail it (a constant's value, exact
   wording, private structure), redesign it around a behavior. Take the expected value from the
   spec, a literal, or a worked example, never from the code under test, its output, or its
   helpers: that expectation passes no matter what the code does. Test at your code's
   [seams](../../canon/seams.md), not the framework's.

6. **Mock only at system boundaries, through injection.** Mock what is across the network or not
   deterministic (another service, time, randomness), passed in as a parameter or fixture. Run
   databases and the filesystem for real or with a local stand-in, and never mock your own modules
   ([dependency categories](../deepen/references/dependency-categories.md)). A fake takes its whole
   shape and what it returns, raises, or writes from an independent source (a recorded response, the
   dependency's docs or types, a contract test), never from what the code under test expects: a mock
   that does what the real dependency never would passes against behaviour that doesn't exist.

7. **See every new or changed test fail for the right reason.** Whether you write the test or
   the code first is your call; write the code by the first rung of the
   [smallest change](references/smallest-change.md) that works. Before the change counts, each new or
   changed test must have run red against code without the change, failing on its assertion with the
   message you expected, not on an import error or a typo. If you wrote the code first, undo the
   production edit in the working tree, run the test, watch it fail, and reapply. A loosened
   assertion must pass a valid alternative result and still fail the old bad one. When a failing test
   is impractical (a rendering detail, a race, a service that cannot be faked), say why in an issue
   comment and run the closest executable check instead: the smoke command `docs/agents/testing.md`
   records under `## Run` first, then a script against the real code or the bundled `/run` driving
   the app. Record its output.

8. **Refactor inside the change.** Leave the code you touched clean. Replace rather than deprecate:
   the old path and its callers go in the same commit, with no compatibility shim, `_old` twin, or
   flag keeping them alive. A wide mechanical rename that cannot land at once belongs to
   `compost:slice` as an [expand-contract](../../canon/expand-contract.md) sequence. An outcome or
   a state the change adds that other code reads gets a type where it is decided (an enum, a
   dataclass or a union), not a string each reader parses again
   ([boundary discipline](../../canon/boundary-discipline.md)).

9. **Instrument new boundaries.** When `docs/agents/observability.md` records a stack and the
   change adds a boundary (a request handler, an external call, a job or queue consumer, an agent
   tool), give it a span or metric in the instrumentation module that file names, named in the
   domain's words, with the ids a later diagnosis would filter on; never a secret or personal data.
   `compost:verify` cites this telemetry as live proof the path ran.

10. **Mutate the code in your head.** For each realistic mutation of the change (a wrong constant or
    comparison, wiring such as a dropped or swapped argument, an output hookup or the signal sent,
    the wrong branch, a missing side effect, an empty return, missing validation for zero, empty,
    None or malformed input, missing authorization), name the test that fails. Close one that
    nothing catches with a case in an existing table or test, following step 4 again. A mutant that
    fails to build is not a kill: rewrite it so it builds. When `docs/agents/testing.md` records a
    mutation tool, run it on the diff to catch what you missed
    ([mutation testing](../verify/references/mutation.md)).

11. **Commit with the issue number.** Before committing, ask Jev whether a new or changed test
    re-covers an existing one, even when you added a single test: run
    `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py duplicate-test repo=. base=<the SHA the branch started from>`,
    and fold every `fold into <test>` into that test as step 4 says. When it can't judge a new test
    (exit 3, a test missing from its `tests`, a language it doesn't read), compare that test against
    its neighbours yourself and say so in your report. When `docs/agents/testing.md` records
    mutation testing for Python, also collect per-test coverage as `compost:thin` does and run
    `thin.py matrix --tests <new node ids>`, then `thin.py verdict`. Take each test the verdict
    flags through step 5 of that skill, a break by hand of the behavior only it seems to pin, and
    fold it when that confirms another test catches the break.

    Run the full suite. A failing test outside the change gets run on the base SHA first. Red there,
    it is pre-existing: handle it as step 2 does. Green there, your change broke it: hand it to
    `compost:diagnose`. Commit with a conventional message that names the issue, such as
    `feat(auth): expire tokens at their expiry instant (#42)`. The issue closes when its PR merges,
    not at commit, and it is not ready for a PR until `compost:verify` and then `compost:review` have
    run on it, whatever its size. Tick this issue's own AC boxes; the parent's checklist is not yours
    to tick. Post any ruling you made on the way as an issue comment: what, why, and the cost if
    wrong.

## Next moves

- `compost:verify` when every AC has a test you have seen fail and the suite is green.
- `compost:diagnose` when a test fails for a reason you cannot explain, or a test outside the
  change passes on the base SHA and fails on yours.
- `compost:deepen` when a test cannot be placed because the interface has no usable seam.
- `compost:slice` when the issue turns out to hold more than one tracer bullet.
