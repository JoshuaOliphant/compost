---
name: verify
description: Proves a change works from fresh evidence before anyone says it does. Use before claiming done, fixed, or passing, before a commit or PR, and when the user asks "is this ready", "verify this", "prove it works", "are the acceptance criteria met", "check coverage", "run mutation testing", "would the tests catch this", or "what could this break".
license: MIT
---

# Verify

A claim that work is done is worth only the evidence behind it, and the evidence has to come from
this tree, run now. A remembered green run, a subagent's "all tests pass", or "it should work"
is not evidence. Read [prove it works](../../canon/prove-it-works.md) for the principle behind every step.

The repo keeps the mechanical part as one verify command, so the next session reruns every check
and a closed issue's criteria stay checked. This skill builds that command when it is missing,
runs it, extends it, and does what no command can: judge whether it ran what changed, and prove
the fact the change is safe because of.

## Steps

1. **Find the gates.** Read the gates `compost:setup` recorded in `docs/agents/testing.md`: the
   test command, the coverage threshold and any recorded exclusions, linters, and type checkers.
   If the file is missing, run `compost:setup` now, then continue. Until it exists, the
   project's CI workflow defines green: what `.github/workflows/*` runs, plus any `pre-commit`,
   `Makefile` or `justfile` check target. Read `docs/agents/observability.md` too; if it is
   missing, run `compost:setup`'s observability step now. Read the E2E entry in `testing.md` and whether
   the parent issue has a `## Frontend` section; step 6 needs both.

   Then find the verify command `testing.md` names. When it names none, build one before running
   anything, by [the verify command](references/verify-command.md), a
   script or task-runner target that runs every gate and checks every issue's AC table.

   Record it in `testing.md` as the gate and commit both.

   A branch must not judge itself with checks it rewrote: read the gates at the base too
   (`git show <base>:docs/agents/testing.md`, likewise the threshold, verify command and CI
   config). A gate the branch dropped or loosened still runs in step 2 at base strength. List the
   branch's edits to its checks:

   ```bash
   python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gate_drift.py <base> HEAD
   ```

   It lists each gate change as JSON (exit 1 when any): a changed gate file, an added weakener,
   a test file left with fewer assertions, a removed test, or a changed permission rule or hook. Rule on each: why the check changed and why that is sound. With nobody there to answer
   (a scheduled or headless run, a worker, or `compost:implement` unless its short path says the user is there), post them as one ruling comment and continue; `compost:finish` lists
   them under Risk.

2. **Run the verify command, and any gate it leaves out, fresh.** Run them in this worktree now. After a gate change, run the base's gates on this tree too;
   one failing fails the run, and only the user can accept that. Read each exit code and all its output. Stop at the first
   failure and read its log before touching anything else: later failures are often its echoes. An e2e test is the exception: it gets one
   rerun, as step 6 says. A failing test outside the change gets
   run on the base SHA first. Red there, it is pre-existing: file an issue, fix it in its own `fix:` commit
   only if it blocks a gate, and post a ruling. Green there, the change broke it: fix it if the
   cause is plain; otherwise hand it to `compost:diagnose`. A warning the gate prints is a finding too: fix it, or say why it stays.
   A flaky test is never skipped, slept past, or retried until green: fix its cause, or delete it in a ruling.
   When a subagent did the work, read `git diff` yourself.

3. **Hold the coverage gate.** The gate is 100% line coverage, measured with the stack's own tool
   as `docs/agents/testing.md` records it ([coverage by stack](references/coverage.md)). Ask Jev
   first: hand `test-value` the missing lines ([jev](references/jev.md)).
   Blocks in `exclude` are the proposed exclusions for the third case below; the rest need a
   test. Exit 3 means Jev is unavailable: sort them yourself. For each missing line:
   - It is behavior: go back to the [build steps](../implement/references/build-steps.md) and fit a test in.
   - It is dead: delete it.
   - Covering it would take a test that proves nothing (asserting a constant, re-testing the
     framework, a `__main__` guard): stop and bring the user the file and line numbers, with a
     proposed exclusion in the stack's own form ([coverage by stack](references/coverage.md)) or a
     lower threshold. Do not pad the suite to reach the number. With nobody there to answer
     (a scheduled or headless run, a worker, or `compost:implement` unless its short path says the user is there), post the proposal as a ruling comment
     on the issue, list it in the PR's Risk section, and continue; the user decides at
     `compost:finish`.

4. **Kill the diff's mutants.** When `docs/agents/testing.md` records a mutation tool, run its
   command over the lines this branch changed ([mutation testing](references/mutation.md)). A
   line that runs is not a line a test checks: each surviving mutant is a change to the code that
   no test noticed. Sort every survivor, and every timeout, by the reference's Triage:
   unprotected behavior goes back to the build steps; an equivalent one gets its reason in the
   report; one in a recorded exclusion stays, and a new exclusion is proposed exactly like a
   coverage one, under the same unattended rule. There is no score to reach; a survivor left
   unsorted fails the step, and so does a run that mutated nothing on lines the tool covers. With a
   tool that edits files in place, run `git diff` after the run and restore any mutant left behind.
   With no tool recorded, skip this step. Lines the tool doesn't reach get the reference's walk check.

5. **Map every acceptance criterion to a passing test.** Build a table from this run's results:
   AC-N, the test's node id, and pass or fail. Find the tests in the AC table
   the build posted on the issue (AC-N to node id); it is the only one, so edit it, never
   post a second. With no issue, keep the table for the pull request. A criterion with no test is unmet, with no judgment call. So is one
   whose test was skipped, deselected, or marked xfail in this run, because a test that did not
   run proves nothing; one that can't run is `unreachable` or `could_not_boot`
   ([proof ladder](references/proof-ladder.md)), never sent back to the build steps; a skip written into the test stays unmet. A passing test can still miss its criterion, so read each test's assertions against its
   Then, in the Given and When the criterion names (only the mapped case of a parametrized test).
   One whose test never checks the Then, checks another outcome, or sets up another situation is
   unmet. Under a parent with a Frontend section, or for an undeclared frontend change (step
   6), a user-visible AC-N needs a passing e2e test that drives the running app; one mapped only
   to a unit test is unmet, and verify fails naming the AC-N.

   A green command proves only what it checks. When no line of its output covers an AC-N, extend
   the repo before claiming anything: a test first (by the build steps), and a new
   check in the command only for what a test can't say. Then run the command again.

   When this issue replaces an earlier issue's behaviour on purpose and removes or rewrites the
   test its AC table names, retire that row instead of weakening the command, by
   [retiring a row](references/verify-command.md#retiring-a-row).

6. **Prove frontend work in the running app.** When the parent has a Frontend section, or the diff
   changes UI files when it has none, follow [frontend](references/frontend.md): rerun a failing e2e test once (a pass is flaky: list it under Risk and file an
   issue; a second failure fails verify, naming the test); screenshot each changed screen and state
   what it shows against its AC-N, then once more filled with worst-case values; run the pixel comparison only against baselines that already
   exist, never creating one. UI files
   under a parent with no Frontend section are an undeclared frontend change: report it, apply this
   step and step 5's e2e rule anyway, and post the finding as a ruling when unattended.

7. **Prove the one fact the change is safe because of.** Most changes that look risky are safe
   because of one fact, such as "this call only evicts entries that are already expired". Name
   it, then push it as far down this ladder as is cheap:
   1. Asserted: you said so. Worth nothing on its own.
   2. Cited: you pointed at the `file:line`, in this repo or in the library's source at the pinned
      version, with the line read from that file alone (`cat -n a b c` numbers across files).
   3. Walked: you traced the bad case step by step and showed it cannot happen.
   4. Ran: a script or test calls the real code and fails loudly if the fact is false.
   5. Reproduced live: the running app shows it. Run the `## Run` smoke command from
      `docs/agents/testing.md` (at the changed path, if it takes one); use the bundled `/run`
      only when `## Run` is missing or `none`. Run its doctor first: a failed doctor means the
      smoke command would drive a stale or someone else's app, so fix that first. After teardown, check the evidence is
      still where `## Run` says. The bundled `/verify` is the user's to run;
      suggest it when they want to see it themselves.

   Report the `## Run` feature-map rows the change touches, each with its result.

   When `docs/agents/observability.md` records a stack and the change runs at runtime, reach the
   last rung through it: exercise the changed path once, then query for its span, log, or metric
   carrying the values the fact depends on ([read the running system](../../canon/read-the-running-system.md)).
   An empty result means the path did not run or the pipeline is down; find out which before
   claiming anything.

   Look where grep stops: the library's own source, JSON a service returns, a database column, a
   feature flag, another program reading the same bytes. Report the rung you reached. Below
   "ran", call the fact unproven. See [the proof ladder](references/proof-ladder.md) for examples.
   When the fact is a performance claim, run
   [the benchmark checklist](../diagnose/references/benchmarks.md) and report its verdict.

8. **Make silent checks prove they ran.** A check that prints nothing when it fails looks the
   same as one that never ran. Before counting it as a pass, show it did work: the number of
   tests collected, the number of files linted, or one run where it caught a planted defect.
   Common cases, such as a runner collecting nothing, are in
   [the proof ladder](references/proof-ladder.md).

9. **Check the comments in the diff.** For Python, run [jev-lint](references/jev-lint.md) over
   the branch first; it reads only Python, so for other languages say so in one line and go
   straight to the manual pass. If it exits 3 (Jev unavailable), say so and do the manual pass. Either way, read every
   comment the diff adds. Keep only legal or license headers; behavior forced by an external
   dependency, platform, or protocol we cannot reshape; a lint suppression whose rule is wrong for
   that line (one hiding a correctness or safety rule means fixing the code); doc comments that
   define a public API contract; and issue or RFC links for a constraint the code cannot express.
   Delete the rest: narration, banners, commented-out code, workaround notes, and history. A
   comment explaining a surprise in our own code means the code needs a better name, an extracted
   function, or a type: change the code and drop the comment.

10. **Report the evidence.** Give the commands and their counts (`214 passed, 0 failed`), the
    coverage result and any proposed exclusion, the mutants run, killed, and sorted as equivalent
    or excluded, the AC table, the Screenshots list (AC-N, raw URL on the screenshots branch, one
    line of what it shows), the Flaky list (each e2e test that passed on rerun, with its filed issue
    id), the safety fact with its rung and the proof output (the telemetry query and what it
    returned, when a stack is recorded), and the comments removed. Post the AC table, in the shape the verify command checks, by editing
    the AC-table comment already on the issue, never adding another. Before saying "done", ask
    Jev whether the output you captured backs each claim: run `claim-backed` with every claim
    and its command's output ([jev](references/jev.md)), and fix or drop each one in `unbacked`.
    Exit 3: reread each output against its claim yourself. Say "done" only
    when every gate is green and every row is met, or is `unreachable` or `could_not_boot` and
    put to the user ([stamp](references/stamp.md)). Otherwise state the actual status.
    When you say "done", and never otherwise, stamp the commit you verified for `compost:finish`
    (fields, and how they record those two outcomes: [stamp](references/stamp.md)):

    ```bash
    uv run ${CLAUDE_PLUGIN_ROOT}/scripts/stamp.py write --json \
      '{"gates": "4/4", "ac": "7/7", "mutants": "41/45", "rung": "e2e"}'
    ```

## Next moves

- `compost:review` when verify said "done".
- The [build steps](../implement/references/build-steps.md) when an AC is unmet (an `unreachable` or `could_not_boot` one goes to the user), or a coverage gap or a surviving mutant is real behavior.
- `compost:diagnose` when a gate fails and the cause is not plain.
- `compost:finish` when review findings are addressed and this run is on the final commit.
