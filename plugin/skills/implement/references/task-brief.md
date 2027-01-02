# Task brief for an issue worker

The brief is the only thing a worker knows about the run. It cannot see your conversation, its
siblings, or the rulings you have in your head, and a background worker cannot ask you a question
mid-task. A field you cannot fill is an issue you have not understood yet; go back to the issue.

Pass pointers for anything the worker can read itself (the issue URL, file paths, commit SHAs), and
paste only what must not drift: the acceptance criteria, the Interfaces block, and the domain terms.
Never paste the history of earlier issues; name the commits instead.

Size it to the issue. A one-file change gets the same fields collapsed into a paragraph.
`<compost's folder>` is the full path that implement's SKILL.md gives; write it out in every brief, because a
worker has no other way to find the build steps or the scripts they run.

## Template

```text
You are implementing issue #<n>: <title>
<issue URL>

## Where this fits
<one or two lines: the parent issue #<p>, what this issue adds, and which issues depend on it>

## Workspace
Your work starts from <feature branch> at <feature SHA>. Work only in your worktree, on branch
<branch> (named `<issue>-<slug>`, so other sessions see the issue is taken). A harness-made worktree starts from the default branch, not the feature branch, so first
run `git switch -C <branch> <feature SHA>` and confirm `git rev-parse HEAD` prints <feature SHA>
before any other work.
<For a teammate: create it first with `git worktree add <path> -b <branch> <feature SHA>`.>
Read this repo's instructions file (AGENTS.md or CLAUDE.md) before editing.
End every comment you post on the tracker with the line `compost-session: <session id>` (on a
local tracker, followed by the time from `date -u +%Y-%m-%dT%H:%M:%SZ`), so other sessions know
this run is still alive. Put `compost-version: <compost version>` on the line directly above it.

## Acceptance criteria (verbatim from the issue)
<the user story and its AC-N scenarios in Given/When/Then>

## Interfaces (verbatim from the issue)
Consumes: <what this issue relies on from earlier issues, with the commits that produced it>
Produces: <what later issues rely on; keep these names and signatures exactly>

## Domain terms
<the CONTEXT.md entries this issue uses, one line each; use these names in code>

## Rulings that bind this issue
<links to ruling comments on this issue or its neighbours, or "none">

## How to work
1. Read <compost's folder>/skills/implement/references/build-steps.md before you write any code, and
   follow it: fit tests into the existing suite, see each new or changed test fail before the code
   makes it pass, and replace old code rather than deprecating it. Where it, or a page it links,
   says ${CLAUDE_PLUGIN_ROOT}, put <compost's folder>. Don't load compost:implement: it runs the whole
   set of issues, and you build one.
2. Load compost:verify and run it in your worktree before you report.
3. Commit with the issue number in each message ("... (#<n>)"). Do not push, merge, or rebase, and leave
   version numbers and the changelog alone: the run bumps them once.
4. Do not spawn subagents, and never a reviewer. Review runs after you report.
5. When something is ambiguous, pick the reading a careful colleague would pick, post it as a
   ruling comment on the issue (Ruling / Why / Cost if wrong), and keep going.
6. Stay inside this issue. Anything else you notice goes in your report as a follow-up.
7. A failing gate gets three rounds of fixes. If it still fails after the third round, stop: post
   a ruling with the failing output on the issue and report DONE_WITH_CONCERNS.

8. When an edit or a read is refused by the repo's own rules, don't route around it: no shell command,
   script, copy or changed rule that gets the same result. Leave the file as it is, post a ruling on the
   issue that names the change you wanted and why, and go on with what doesn't need it.

## Report
Reply in under 15 lines:
- Status: DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT
- Branch and head SHA, and the commits you made (short SHA and subject)
- Each AC-N and the test that proves it
- What you ran to verify, with the result (for example "pytest: 214 passed, coverage 100%")
- Rulings you posted, as links
- AC-table rows in other issues your change retires (`superseded by #<n>`), for the orchestrator to apply
- Concerns and follow-ups, if any

Use DONE_WITH_CONCERNS when the work is complete but you doubt part of it, or when a gate is still
red after three rounds (rule 7): the orchestrator settles that before review. Use BLOCKED or
NEEDS_CONTEXT only when every path forward is a guess, and put the specifics in the reply.
```

## Handling the report

- **DONE:** land it (merge into the feature branch, run the suite), then review.
- **DONE_WITH_CONCERNS:** read the concerns. Correctness or scope doubts get settled before review;
  observations go to review with the diff.
- **NEEDS_CONTEXT:** give the missing context and resume the same worker.
- **BLOCKED:** change something before retrying: more context, a more capable model, a smaller issue
  (through `compost:slice`), or a ruling that settles the conflict. Never resend the same brief to the
  same model unchanged.

## Supervising workers

A worker's status text says what it means to have done; its branch shows what it did. Judge the
branch.

- **Progress is commits.** Workers commit but don't push; their worktrees share this repo, so read
  the branch here (`git log <feature SHA>..<branch>`). A worker with no new commit for a long
  stretch, or that reruns the same failing command, has stalled or is looping. Stop it and replace
  it; don't wait it out.
- **Retry by cause.** Name why it stalled (missing context, an issue too big for one lane, a flaky
  tool) and change that before the retry, as BLOCKED does above. After two retries of one issue,
  take it out of the window and replan: slice it, or rule on it.
- **Check a late result against now.** A stopped or replaced worker can still report. Compare what
  it returns with the feature branch as it stands: nothing lands twice, and only commits or
  findings no other worker has go on, to a fresh worker or to you.
- **Read the diff, not the report.** Before landing, read `git diff <feature SHA>...<issue branch>`.
  A review verdict or a green run covers the head SHA it ran on; a later commit needs its own.
- **Read live state before you report it.** Before saying an issue landed or a PR is green, read
  the branch and the PR as they are now (the PR through the tracker doc's commands), not as a
  worker last described them.
- **Account for every worker.** At close-out each one spawned is landed, replaced (by which), or
  absorbed into another issue's work.
- **Never message a worker to check on it.** A message wakes an idle agent and starts it working
  again; read its branch instead.
