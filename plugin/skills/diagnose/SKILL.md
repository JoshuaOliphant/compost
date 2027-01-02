---
name: diagnose
description: Finds a bug's root cause by first building a fast, deterministic check that goes red on it, then tracing it back to where it starts, one variable at a time. Use before proposing any fix, when something is broken, throwing, failing, flaky, slow, or regressed - "debug this", "diagnose", "why is this failing", "this test is flaky", "it broke after the upgrade", "it only fails after a restart", "this got slow" - or when a defect turns up mid-implementation.
license: MIT
---

# Diagnose

The goal is a fix at the root, proved by a check that went red on this bug before the fix and green
after it. The why is in [fix root causes](../../canon/fix-root-causes.md) and
[prove it works](../../canon/prove-it-works.md).

## Redact

Redact every secret before you show a command, its output or a captured log: write `<REDACTED>` in
its place, and quote only the lines that carry the signal. Have the check read credentials from the
environment. If what is left can't show the bug, say so.

## Steps

1. **Read before you touch anything.** The whole error, the recent changes to the paths involved
   and to dependencies, config and environment, `CONTEXT.md` and the ADRs for the area. When the
   error names a third-party API or follows an upgrade, read that dependency's docs and changelog
   for the installed version ([read the docs](../../canon/read-the-docs.md)). If
   `docs/agents/observability.md` is missing, run `compost:setup`'s observability step first; when
   it records a stack, query it for the failing run
   ([read the running system](../../canon/read-the-running-system.md)). Take every line number you
   quote from that file read alone: `cat -n a b c` numbers across files.

2. **Build the feedback loop.** One command, already run, that drives the real code path, asserts
   the user's exact symptom, gives the same verdict every run, takes seconds, and runs unattended. A
   flaky bug needs a pinned, high reproduction rate instead of one verdict, and each cut and the fix
   are judged by the rate over the same N trials. An agent eval, where the bug is what an agent did,
   is slow and flaky by nature: iterate on single trials and judge it by its rate too. A flaky test
   is never skipped, slept past, or retried until green: fix the cause this loop finds, or delete
   the test with the reason in a ruling when none turns up. Ways to build one, from a failing test
   to an agent eval to a script a person drives ([`hitl-loop.sh`](scripts/hitl-loop.sh)), are in
   [feedback loops](references/feedback-loops.md).

   **Show the red before the first edit.** Run the command and put its failing output, redacted,
   where the user will see it (your reply, the issue, the PR, or the run transcript) before you edit
   any file the check does not itself own. The output must show the user's symptom, not a
   neighbouring failure. A check you have only read, reasoned about, or run against something else,
   such as inspecting an SDK's fields or a function's signature, is not a red check. With no test
   suite in the tree, write the check as a throwaway script or a new test; the check is the one file
   you may add before this proof exists. No red output on record, no edit.

   If you cannot build one, don't guess at a cause or a fix. Say what you tried and ask for an
   environment that reproduces it, a redacted captured artifact (a log dump, HAR, or core dump), or
   permission to add temporary instrumentation in production. With nobody there to answer (a scheduled or headless run, a worker, or
   `compost:implement` unless its short path says the user is there), post that request as a ruling comment on the issue, list it in the PR's Risk section,
   and carry on with the rest of the work; the user decides at `compost:finish`.

3. **Find the origin.** Where the error surfaces is rarely where it starts: shrink the scenario one
   cut at a time, rerunning the loop after each, until every remaining part is needed to go red, and
   follow the bad value back to the code that first produced it. When the cause isn't plain by then,
   write 3 to 5 ranked hypotheses, each with a prediction a probe can disprove, post them where the
   user can re-rank them, and test them without waiting. Change one variable per probe, and start
   every debug line with one unique prefix, such as `[DEBUG-a4f2]`, so one grep cleans up.
   [Tracing](references/tracing.md) covers a value passed down a deep call chain, a test that
   pollutes shared state, several components in one path, failures that only follow a restart, and
   similar code that works. For a performance regression, measure a baseline first and vet each
   number against [the benchmark checklist](references/benchmarks.md).

   Independent hypotheses can be probed at once by subagents, each in its own worktree; probes that
   touch the same files or state run in order. An isolated worktree starts from the default branch,
   not the code you are debugging, so give each the loop command, its hypothesis and the SHA under
   investigation, ask for the probe's output with the verdict, and have it run
   `git switch -C <branch> <SHA>` before probing.

4. **Fix at the root, with a regression test at a real seam.** Handle the triggering state where the
   code broke only if the system may legitimately be in it (an empty cart, a user with no email). If
   that state should never exist, a guard there silences the symptom and leaves the bad value in
   flight: fix what produced it, and reject a bad value from outside where it enters
   ([boundary discipline](../../canon/boundary-discipline.md)). Validation at every hop is only for
   critical paths the user has named ([critical paths](references/critical-paths.md)). Then search
   for the same mistake elsewhere and fix those too.

   The regression test runs the bug as it happens at the call site ([seams](../../canon/seams.md)),
   goes in the existing suite beside its neighbours, and is seen failing before the fix. If you forced
   that red by mutating code or a fixture, diff against a pristine copy to prove the mutation landed.
   To find the neighbours, ask Jev first: run `find-test` with the repo and the bug as a criterion,
   "Given <the minimal repro>, When <the call>, Then <the correct result>"
   ([jev](../implement/references/jev.md), which lists the languages it reads). For another language, or
   on exit 3 or exit 2 with `no tests found`, say so in one line and grep the suite for the code under
   the fix. If no seam reaches the bug, that is the finding: note it and hand it to `compost:deepen`.

5. **After three failed fixes, stop fixing.** Count them. The same goes for fixes that each surface
   a new problem somewhere else, or one that needs sweeping rework to land. The design is wrong, not
   the hypothesis: write up what each fix revealed and take it to `compost:deepen`. If reshaping it
   changes an approved spec, bring it to the user; that is an architectural approval.

6. **Clean up and record.** Before calling it done:
   - The red output from step 2 is on record, and the same command now passes on the full scenario.
   - The regression test passes, or the missing seam is written down.
   - `grep` for your debug prefix returns nothing; throwaway harnesses are deleted.
   - The cause goes in the commit message, and on the issue when there is one.
   - If the deciding fact took a deep dig, propose the cheap, always-on signal (a log field, a span
     attribute, a sharper error message) that would have shown it at first look.
   - If review could have caught the root cause and no test or lint rule can, propose a check for
     the repo's `REVIEW.md`, in the shape [the starter](../setup/references/review-md.md) gives,
     with this bug's issue or commit as its Source. The user adds it; unattended, put it in a
     ruling comment on the issue instead.

   Most "no root cause" verdicts are unfinished investigations. When the cause really is outside the
   repo (another service's timing, a platform quirk), record what you ruled out, handle it at the
   boundary with a clear error or a bounded retry, and add the signal that would catch it next time in
   the instrumentation module `docs/agents/observability.md` names.

## Next moves

- `compost:implement` when the defect came from an issue in flight: return to it with the fix in.
- `compost:verify` when the fix is in and the project's gates need running.
- `compost:deepen` when there is no real seam for the regression test, or three fixes have failed.
- `compost:slice` when the root cause needs more than one change to put right.
- `compost:review` when this was a standalone fix and it is ready for review.
