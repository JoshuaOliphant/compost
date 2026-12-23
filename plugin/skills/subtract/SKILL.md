---
name: subtract
description: Runs the five-step algorithm on a process, workflow, pipeline, skill, or feature in its fixed order - question every requirement and who owns it, delete every part that can go (if under a tenth of the deletions come back, it did not delete enough), simplify only what survived, then speed it up, then automate. Use when the user says "question the requirements", "what can we delete", "make the requirements less dumb", "strip this down", "simplify this process", "this workflow is too heavy", "run the algorithm on", or "before we automate this", or asks to speed up or automate something no one has yet tried to delete.
license: MIT
---

# Subtract

The commonest mistake of a smart engineer is to optimize a thing that should not exist; an
agent's is to automate it. This skill runs the five-step algorithm Musk repeats at Tesla and
SpaceX (Walter Isaacson, *Elon Musk*, 2023): question the requirements, delete, simplify, speed
up, automate. The order is the method. Each step works only on what the step before it left, so
no step runs early and none is skipped: a step simplified before anyone tried to delete it is
effort spent on a part that may go. The why is in
[subtract before you add](../../canon/subtract-before-you-add.md).

A target is anything made of parts or steps: a CI pipeline, a release process, a skill's steps, a
hook, a feature's options, a config, a recurring chore. Some parts have a compost skill that
deletes or reshapes that kind of thing with better evidence than this skill has; subtract finds
them as parts and hands them on.

## Steps

1. **Pin the target and its check.** Name the target, what it is for (the outcome someone would
   miss if it went), and the check that shows it still delivers: a gate, the smoke command in
   `docs/agents/testing.md`'s `## Run`, an end-to-end run, a metric. Without a check, a deletion
   can't be judged; build one first, or say in the report that the deletions are unproven. Then
   list every part: each step, check, option, flag, file, hook, doc rule, scheduled run. Read the
   code and `git log`, not only what the docs say the target does.

2. **Question every requirement.** For each part, write the requirement it serves and that
   requirement's owner: a named person, an issue, an ADR, or a commit whose author gave a reason.
   "The team", "CI", "best practice", and "it was always there" are not owners, and a requirement with no owner is a recommendation,
   not a rule. Sort each:
   - **Hard:** physics, or a contract with someone outside the repo (a published interface, a
     regulation, users' data), or a test pinning behavior its owner still wants.
   - **Owned:** a named owner whose reason still holds today. Check the reason against now, not
     against the day it was written.
   - **Recommendation:** no owner, or an owner whose reason no longer holds. It may go.

   Then make the requirements less dumb: merge duplicates, drop one that only serves another
   already met, loosen one stated more precisely than anything needs. When the user owns a
   requirement you would drop, ask them; when someone outside the session owns it (an upstream,
   another team), file the question rather than decide it.

3. **Delete every part you can.** Try every part, the hard and owned ones included, so each gets a
   ledger row. Delete for real, on a branch, every recommendation and every part whose requirement
   another part already meets, one commit per part so each can come back alone, then run the step
   1 check. For a hard or owned part, write down what its deletion would break that nothing else
   covers; when you can't name it, it is a recommendation after all and goes. Put a part back only
   on evidence: the check goes red for a requirement that survived step 2, a real use turns up (a
   caller, a log line, a run that needs it), or the owner says no. "Might need it", "cheap to
   keep", and unease are not evidence. Keep a ledger, one row per part tried:

   | Part | Requirement (owner) | Sort | Commit | Outcome | Evidence |
   |---|---|---|---|---|---|

   Outcome is `deleted`, `came back`, or `kept` (argued for, never deleted); the parts that
   survive are those whose row says `came back` or `kept`.

   The put-back rate is the share of deleted parts that came back, given as a count ("2 of 14").
   When fewer than 1 in 10 came back (with under ten deletions, when none did), you were too
   careful: run another round over what you kept, with a higher bar. A part the user owns stays only
   when they reaffirm the reason today; one owned by an issue, ADR, or commit stays only when its
   reason still holds against today's code, checked again; one owned outside the session stays,
   with its question filed. A part pinned only by a test of the repo's own is owned, not hard; a
   part another surviving part could cover with a small change goes. Stop when a round puts
   back a tenth or more, or finds nothing new to delete, and say which. Docs go to `compost:prune`
   and tests to `compost:thin`, which weigh their parts against the code and a kill matrix; enter
   what they delete and keep in the ledger. A deletion that reaches past the repo (data, a
   published interface, a job on a server) waits for the user's yes; inside an unattended run,
   everything else stays on the branch for review.

4. **Simplify what survived.** Commit the deletions first, so each step's diff reads alone. Then
   work only on parts whose ledger row survived. Fewer moving parts, branches, files, and
   options; plainer names; steps that always run together become one. A module whose interface is
   the trouble goes to `compost:deepen`. When the simplest form of a part is no part, go back to
   step 3: step 3 missed it, and adding an abstraction to tidy it is the mistake this order exists
   to stop.

5. **Speed up what is left.** Only parts whose ledger row survived. Measure first: time each one on a
   real run and work on the slowest, by the method in diagnose's
   [benchmarks](../diagnose/references/benchmarks.md). Count cycle time too, the wait until
   someone learns a change is wrong, since a slow loop is paid on every change. Run the step 1
   check after each speedup.

6. **Automate last.** Automate only what has a surviving ledger row and repeats: a script, a hook, a CI
   check, a scheduled run, a Jev check. An automated step is harder to question later, so a part
   no one could justify in step 2 never gets automated. Put a step on a trigger or schedule only
   once 9 of 10 of its latest real outputs were usable as they came, with no hand fix; count them and
   give the count in the report. Under 10 runs, or under 9 usable, it stays a step someone runs
   and checks. When a mistake keeps recurring, prefer a check that makes it impossible ([make mistakes impossible](../../canon/make-mistakes-impossible.md)).
   When the part is the user's own way of working, tell them to run `/compost:automate-me`, which
   only they can start.

7. **Report.** Lead with counts: parts before, deleted, put back, the put-back rate, and rounds.
   Then the requirement table with each owner, the ledger, what was simplified, timings before and
   after, what was automated, and what waits on whom. File an issue per change found but not made:
   an owner who said wait, a deletion past the repo, a behavior change the user reviews first.

## Next moves

- `compost:verify` on the branch before calling any deletion done.
- `compost:prune` and `compost:thin` for the docs and tests step 3 found.
- `compost:deepen` when step 4 lands on a module's interface.
- `compost:finish` to open the pull request.
