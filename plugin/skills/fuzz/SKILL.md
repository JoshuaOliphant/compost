---
name: fuzz
description: Sets up a fuzzer for the part of an app that stores something, checks the promises it makes across long made-up sequences of steps, and proves with planted bugs that the fuzzer can see before a weekly run is scheduled. Use when the user says "fuzz this", "find crashes or lost data", "set up a weekly fuzz run", "prove the fuzzer", or "run the fuzz pass".
license: MIT
---

# Fuzz

The bugs that lose or hide a person's work tend to sit in sequences no test tried: edit, update, get
killed, run again. A fuzzer makes up such histories and checks what the app promises after every step.

A fuzzer that finds nothing looks the same whether the app is sound or the fuzzer is blind. So the
center of this skill is the proof: bugs put in on purpose, some by a reviewer who never saw the
others. **No run counts, and nothing is scheduled, before the proof.**

The fuzzer belongs to the repo, since the promises are the app's own. Read
[what blinds a fuzzer](references/what-blinds-a-fuzzer.md) before you plan one.

## Where to start

Read `docs/agents/testing.md` (if it is missing, run `compost:setup` now, then continue). Its
Fuzzing section says where this repo stands:

- no section: step 1, or step 2 when the tracker holds an approved plan
- an unfinished proof: step 3, even when asked for the schedule; say what is missing
- a finished proof: step 4 when asked for the schedule, step 1 for another target, otherwise step 5

## Steps

1. **Plan it.** Pick one target: commands, endpoints or functions that share stored state. Choose by
   what a person would lose and by the repo's own evidence: `CONTEXT.md`'s semantic invariants, the
   feature map, closed bug issues. Name up to two you passed over, and why. A repo that stores
   nothing gets no fuzzer: say so, and point to `compost:implement`'s property tests.

   Post the plan as a bounded spec (`compost:spec`):
   - **The promises,** each with its source: an invariant, a doc, an error message, a past issue. Ask
     about one with no source, or mark it (assumed). Start from these, and say why any doesn't apply:
     nothing the person made is lost without a word; a step that says it worked did what it says and
     nothing else; a step that refused changed nothing; a step with no reason to refuse works; no
     change that should be shown is hidden; the person can always see where they are and go on; a step
     cut part way (disk full, stopped, killed) can be run again; two at once both count.
   - **Stand-ins** for anything real: mail, money, live services, databases, the home folder. A target
     that can't be separated from the real thing is not fuzzed.
   - **The library** it adds (Hypothesis, fast-check, proptest), and what the fuzzer won't see.
   - **As criteria,** what steps 2 and 3 ask for, so the build isn't done without the proof.

   **The user approves this plan before anything is built, every time.** Unattended, post it and stop.

2. **Build it** with `compost:implement`. What has to be true, however you do it:
   - It checks every promise after every step. A step that never ends is a failure too.
   - A case is plain data, and a failure comes out with nothing in it that it doesn't need.
   - One command each: run for N minutes, given a file of names already filed; play one case and
     show each step's output; prove.
   - It exits 0 for nothing new, 1 for news, 2 when it didn't start, failed, or hardly did anything.
     2 wins over 1. News is a new failure, or a known one that is fixed, back, or breaks another way.
   - A failure's name says which promise broke, where, and what is unusual about the input when
     something is, so an ordinary input failing the same check is still new.
   - A test shows that a run writes only in its own temporary folder.
   - The repo's tests play the same histories every time, in under a minute, and every kept case. An
     open case has to break, and a fixed one has to pass.

   File every cause the first runs find, by step 5's checks but without its limit, and keep its cases
   in the repo as open. Leave out a possible security weakness, and keep the fixed histories clear of it.
   Write the Fuzzing section from [the template](references/what-blinds-a-fuzzer.md#the-fuzzing-section),
   with the proof as unfinished.

3. **Prove it.** Plant at least one bug for each promise, one for each command that stops working
   altogether, and every bug the repo has already fixed in this target. The prove command puts them in
   one at a time and says how many histories each took to see. A bug counts as seen only when it
   breaks a history in a way that the app without it doesn't, under a name not already known.

   Then give a fresh subagent a copy of the app and the fuzzer, without the list or the git history,
   and have it plant five more that a person would mind. Teach the fuzzer each one missed, add it to
   the list, and send a new reviewer. You are done when a round misses none, or after three rounds. If
   you can't start subagents, the proof stays unfinished: say so and stop. Record it in the section.

4. **Hand over the schedule.** Weekly is usually enough. Give the user the text below, how long a run
   takes, and what it needs: a session that can clone the repo, run commands and reach the tracker,
   with no push access and no compost. **Creating the schedule is theirs.**

   > Clone <repo> into a new folder and do the run described under "The weekly run" in
   > docs/agents/testing.md. Say nothing only when both commands exit 0.

5. **The pass.** Do what "The weekly run" says. In short:
   - Run the fuzzer with the names already filed, then the proof. A refactor can blind a fuzzer: a
     planted bug that goes unseen means the fuzzer needs work, not a quiet week.
   - Play a new failure again from a new clone, then do the same steps by hand with the app. Many
     first failures are the fuzzer's own. Those share one issue.
   - File what is left in the repo's tracker, one issue a cause, at most three a pass, the costliest to
     a person first. Name the others in the report. The issue holds each name, the hand steps, their
     output, and the case, which joins the repo with the fix.
   - A failure that runs code, writes outside the app's folders, or shows one person's data to another
     may be a security weakness. It goes in no commit, pull request or public log. File it, labelled
     ready-for-human, only in a tracker private to the user or their team that isn't files in the repo.
     Otherwise tell the user in the report, every week. Its case joins the repo only after the fix is
     released.

## Next moves

- `compost:diagnose` for a filed failure, starting from its case.
- `compost:sift` picks up the small ones.
