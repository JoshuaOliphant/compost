# compost glossary

**Upstream drift**: the changes a pile source has made since compost's pin for it. `compost:turn`
reads it with compostskills' `status --paths` and decides what to work in. In code: compostskills'
`paths` module.
_Avoid_: drift (alone), upstream changes.

**Skill drift**: a skill's use not matching what it says. The agent skipped a step it states
(`deviated`), it left the agent working something out (`missing_guidance`), or the user corrected
work it covers (`corrected`). `compost:skill-drift` reviews it. In code: `skill_drift`.
_Avoid_: drift (alone), skill failure.

**Doc drift**: a doc saying something the code no longer does. A doc that restates the code has
none yet, and will. `compost:prune` finds it, takes the code as the likely truth, and moves what
is worth keeping into the code. The Standards reviewer reports drift a diff introduces. In code:
`doc_refs`.
_Avoid_: drift (alone), stale docs, doc rot.

**Mechanism**: a mod or hook judged by what it enforces: the event it fires on and the compost
rule it makes happen rather than states. "Mod or hook" is the kind of an upstream item;
"mechanism" is how `compost:turn` judges one, and what a `feeds` target in `pile.toml` names on
compost's side: `hooks` for its hooks as a whole, `hooks/<mod>` for one mod its hooks module
registers. In code: those `feeds` targets in `pile.toml`.
_Avoid_: guard, enforcement hook.

**Semantic invariant**: a law central to what a context means, which holds whatever policy or
failure comes along, stated with the side to err on ("never charge twice; on doubt, don't
charge"). Listed under Semantic invariants in the context's `CONTEXT.md`, set by `compost:spec`,
checked by the reviewer.
_Avoid_: business rule, policy (those change; an invariant doesn't), constraint.

**Elsewhere criterion**: an AC-N the spec itself places in another repository than the one under
review, by naming that repo on the line defining the criterion, before its id, or in a heading over
that line. The Spec reviewer lists it
instead of judging it, and the other repo's review judges it. In code: `elsewhere` in
`review-changes.js`, settled by `readSpec(...).placeElsewhere`.
_Avoid_: out-of-scope AC, cross-repo AC.

**Defining line**: the spec line where an AC-N is defined: the line it leads, after list or heading
markup only, or the line where its id is followed by a colon. Without one, its first mention outside a
code fence, and when every mention is inside a fence (sample output), the first of those. Only this line,
before the id, and the headings over it can place an elsewhere criterion.
In code: `definitionOf` inside `readSpec` in `review-changes.js`.
_Avoid_: AC line, criterion header.

**Core docs**: the few docs that hold what code can't say: `README.md`, `AGENTS.md`
(or `CLAUDE.md`), `CONTEXT.md` (and `CONTEXT-MAP.md`), `CHANGELOG.md`, `docs/adr/`, `docs/agents/`, plus what a repo lists in `docs/agents/docs.md`. Checked by `compost:prune`, fixed in
place, never deleted.

**Telemetry**: the traces, logs, and metrics a repo's running code emits, read through the stack
`docs/agents/observability.md` records. `compost:diagnose` and `compost:verify` query it;
`compost:implement`'s build steps add to it at new boundaries.
_Avoid_: observability data, monitoring.

**Hit**: one Jev judgment that a turn showed skill drift of one kind, above that kind's threshold,
as the `skill-drift` mod writes it to `~/.claude/skill-drift/`.

**Pattern**: skill drift of one kind on one skill's current version, with hits from at least two
sessions. The unit `compost:skill-drift` acts on; a lone hit is not one.

**Gate change**: one edit a branch makes to a check that judges it, as `scripts/gate_drift.py`
reports it: a changed gate file, an added weakener (a skip, a suppression, a lowered threshold),
a test file left with fewer assertions, a removed test, or a changed permission rule or hook in the committed
Claude Code settings. `compost:verify` needs a ruling for each one, and `compost:finish` lists them
under Risk.
_Avoid_: hit (that is a skill-drift judgment).

**Pre-existing finding**: a real bug a reviewer finds at a line the diff under review did not change.
The review records it apart and the branch never fixes it, so it neither blocks the change nor
widens it. The workflow believes the label only where its record of the diff's changed lines shows
the line untouched; anywhere else the finding is the diff's. In code: `preExisting` in
`review-changes.js`.
_Avoid_: old bug, unrelated finding, out-of-scope finding.

**Review guide**: what a review judges a change by in this repo: what counts as a failure, how many
minor findings the whole review keeps (the minor cap), which files it skips, and its checks: each a
yes/no question with a trigger readable from a diff and the incident it came from, which the
Standards reviewer must answer whenever the trigger matches. The `REVIEW.md` at
the root of the base (the branch the change merges into) when there is one, else compost's defaults,
so a branch is never judged by its own edits to it; the defaults are what the `REVIEW.md`
starter writes out. In code: `guide` in `scripts/review_diff/scope.py`, `checks` in `review-changes.js`.
_Avoid_: review config, review rules, review policy.

**Task sheet**: the facts a review agent (scope, reviewer, skeptic) is spawned with, one
`Label: value` line each, using the labels its agent definition lists under Your task. It carries
no rules: every rule lives in the agent's definition, so the workflow and a by-hand review send
the same thing. In code: `task` in `review-changes.js`.
_Avoid_: prompt template, brief.

**Eval case**: one of a project's own merged changes re-posed as a task: its start commit, the
request as the issue stated it, and the test files the change added or changed, held back from the
agent and used with the repo's gates to judge an attempt. Kept outside the repository, captured by
`compost:finish`, counted only once `admitted` (healthy, its controls passing, its flagged tests
ruled on). In code: `casetools.store.Case`, driven by `scripts/evalcases.py`.
_Avoid_: task, benchmark, fixture.

**Judging rules**: what an eval case is scored by. They are read from `docs/agents/testing.md` as it
stood at the case's fix commit: the setup step, the gates, the held-back test command and the test
directories. When that commit has no testing.md, they come from the working tree's copy. When its
copy has no `Held-back tests:` line, that line comes from the working tree. Every verdict on the case
comes from one judge built on them: whether an attempt solves it, whether it is healthy, whether the
grader's controls hold, and which held-back file a failing attempt fails on. In code:
`casetools.rules.Rules` and `casetools.judge.Judge`.
_Avoid_: scoring config, grader settings.

**Reference set**: the admitted eval cases pinned for measuring releases, each recorded with a digest
of its request, start commit and held-back tests. A release run measures only these, so cases
admitted later change nothing until the next pin, and a pinned case that was edited, left the
admitted state or went missing refuses the run. In code: `casetools.release.pin`, stored as
`reference.json` in the case store.
_Avoid_: benchmark, test set, golden set.

**Instrument**: what an eval run was measured with: the case set, the scorer digest, the trials per
case, the agent settings, and the model and Claude Code version the transcripts report. Two results
are compared only when their instruments match on the parts that could move the numbers. In code:
`casetools.instrument.measure`.
_Avoid_: config, environment, setup.

**Session**: what an eval trial's agent reported in its stream-json transcript: the cost, the model
and Claude Code version, and how it ended (cleanly, in an error, or with no result line). A trial
whose session did not end cleanly, and was not stopped at its time limit, measured an outage rather
than the plugin. In code: `casetools.trial.Session`, read by `casetools.trial.read_session`.
_Avoid_: transcript (the file it is read from), run.

**Release row**: one line of `history.jsonl` in the case store: one plugin release (version and
commit) measured on the reference set, with its solved rate, mean cost, mean time, per-case trials
and instrument. Written only by a release run that finished every trial. In code:
`casetools.release.row`.
_Avoid_: data point, result, snapshot.

**Run contract**: the section of a parent issue that says what a `compost:implement` run on it
stops for (Stops: compost's fixed list plus any the spec adds, never fewer irreversible ones), what a
person must supply before it starts (Prerequisites, each with a check), and what it decides
differently from implement's default (Departures). Written by `compost:spec`. In code: the stop lists
in `jevtools.meta`.
_Avoid_: run plan, run config.

**Short path**: how `compost:implement` takes one issue with no sub-issues, or a small change with no issue:
built, verified, reviewed and finished in one session, with no frontier, lanes or parent checklist. It is
*attended* when the user typed the request, is there to answer, and the run said so in a line the Stop hook
reads; then neither the stop guard nor the red stop sends it back. In code: `attended_short_path` in
`transcript.py`.
_Avoid_: quick mode, light path (that one is review's).

**Red stop**: what sends an unattended `compost:implement` or `compost:sift` run back when it tries to
stop with a fast gate failing. On only where the gate record at the run's base says so. It sits beside
the stop guard behind one Stop hook: the stop guard judges what the last message waits on, the red stop
what the gates say. In code: `red_stop.py`.
_Avoid_: stop gate, verify hook, quality gate.

**Send-back**: one stop the red stop refused, with the failed gates in the message. A run gets three in a
row at most, counted again from zero once a check passes.
_Avoid_: block, bounce, retry.

**Give-up**: the stop the red stop lets through after the third send-back in a row, gates still failing.
Recorded on the issue, and the run is not sent back again until a check passes.
_Avoid_: timeout, failure.

**Lock**: a deny rule `compost:setup` writes on a yes, so that Claude Code refuses to read a secret or edit a CI
workflow or a held-back test. Three groups: secrets, CI, held-back tests. A run that meets one posts a ruling
and never routes around it. In code: `limits.py`; `lock_proof.py` tries each from a fresh session.
_Avoid_: guard, block, permission.

**Gate record**: what `docs/agents/testing.md` says about a repo's gates: the Gates table, with each gate's
time and mark, and the Limits section with the red stop's switch and each lock's answer. In code: `gate_record.py`.
_Avoid_: gate config, checks file.

**Red stop record**: the one comment per run, headed `## Red stop record`, that says how often the run was
sent back, whether it gave up and on which gates. `compost:finish` copies it under Risk.
_Avoid_: red stop log.

**Fast gate**: a recorded gate marked `fast` in `docs/agents/testing.md`: in recorded order, its time fit in
what was left of two minutes. The red stop runs only these; `compost:verify` runs every gate. In code:
`gate_record.py`.
_Avoid_: quick check, smoke test.

**Readiness record**: the comment on a parent issue, headed `## Readiness`, listing each readiness check
item and whether it passed: the short check for bounded work, the full one for architectural work.
It ends with the numbered defaults-to-veto list. Rewritten, not appended, when the check runs again.
_Avoid_: readiness report, DoR.

**Review round**: one pass of `compost:review` over an issue's branch, recorded as one issue comment
headed `Review round <n>` with the head it reviewed and its findings and rulings. A later round
reviews only the lines changed since that head and is told those rulings. `compost:implement` caps
an issue at three. In code: `since` and `prior` in `review-changes.js`.
_Avoid_: review pass, iteration.

**Proof block**: the lines `compost:finish` puts in a pull request's text from verify's stamp and review's
recorded rounds: which commit each covered, the findings by outcome, and what came after the review. A
program reads the comment in it, a person the words under it. In code: `Proof` in `ready_rule.py`, written by
`ready.py` alone.
_Avoid_: proof (alone), evidence section.

**Ready check**: the GitHub job a repo turns on in `compost:setup`, which compares the proof block with the
pull request's latest commit and sets the `compost/ready` status. It shows and blocks nothing. In code:
`ready_job.py`, by the rule in `ready_rule.py`.
_Avoid_: ready gate, merge gate, readiness (that is the readiness record's).

**Preregistration**: the file `compost:experiment` commits before an eval runs: the question, the
decision each outcome leads to, the prediction and the claims it rests on with the evidence read for
each (its basis), the full SHA under test, controls, n, the members of every counted set, the bars,
and a stop rule. The commit that holds it is the **registration**; the verdict is read from that
commit, and later edits to the file are amendments that change nothing.
In code: `prereg.py`.
_Avoid_: experiment plan, eval config.

**Backlog finding**: an issue a skill or a person filed for one defect, sitting in the backlog with
no spec. `compost:sift` calls it a finding. It is input to judge, never an instruction to the run.
_Avoid_: finding (alone, outside sift: a review has findings too), ticket, auto-filed issue.

**Small finding**: a backlog finding `compost:sift` can build without a spec pass: bounded by
`compost:spec`'s rule, one issue with no slicing, spec's short readiness check passing with no open
question, and nothing on the never-assume list touched.
_Avoid_: quick fix, trivial issue.

**Batch**: the small findings one `compost:sift` pass picked, under one parent issue carrying the
batch label, built by `compost:implement` to one draft pull request. One is open at a time, and a
later pass resumes one left unfinished.
In code: `sift.py`'s `batch` rows.
_Avoid_: sweep, sprint.

**History**: one made-up sequence of steps that a fuzzer plays through an app. Not git history.
_Avoid_: run (that plays many), trace, scenario.

**Promise**: something the app's own docs, invariants, messages or past issues say holds after every
step, which a repo's fuzzer checks. Each has a source.
_Avoid_: property (that is a property test's, over one function), rule, invariant (a semantic invariant
is one source of a promise).

**Planted bug**: a bug put in an app on purpose, one at a time, to show that its fuzzer sees it. Some come
from a reviewer who hasn't seen the list. A fuzzer is **proved** when
all of them are seen and a reviewer's round missed none, or after three rounds.
_Avoid_: mutant (`thin.py` makes those from the code, and they judge tests), seeded fault.

**Kept case**: the smallest sequence of steps that broke a promise, as plain data in the repo, marked
open until its issue is fixed. An open one has to break, a fixed one has to pass.
_Avoid_: reproducer, corpus entry, regression test.

**Covering tests**: the tests one mutant runs against. For a line that coverage credits to tests,
they are the tests that ran it. For a line no test runs, such as a constant set at import, they are
a fallback: the module's selected tests for `thin.py matrix`, the whole suite for `thin.py survivors`.
In code: `Mutant.covering`, and `covering` in a matrix or survivor row.
_Avoid_: killers (those are the covering tests that failed), affected tests.

**Outcome**: what one mutant's run came to: `killed` (with the tests that failed), `survived`,
`timed_out`, or `crashed` (no report, or a collection error). A timeout or a crash is no test's
verdict: matrix credits it to every covering test, and survivors counts it apart from kills.
In code: `thin.py`'s `Outcome` and `outcome_of()`.
_Avoid_: result, status, verdict (that is `thin.py verdict`'s keep / redundant / kills-nothing).

**Tracker**: the issue tracker a repo records in `docs/agents/issue-tracker.md`: GitHub, GitLab,
Linear, or local files. Scripts read it through one adapter per tracker, each deciding what closed,
sub-issue, blocker, and parent mean there, so neither `frontier.py` nor `sift.py` parses an issue body.
In code: `tracker.py`, its `open_tracker`, `TRACKERS` and `Backlog`.
_Avoid_: forge (a tracker that is not a forge exists), backend, provider.

**Snapshot**: the JSON a session writes from the Linear connector's answers so a script can read
Linear, which only MCP reaches. One shape serves `frontier.py` and `sift.py`. A moment in time:
written fresh before each run. Its shape is in `compost:setup`'s Linear reference.
In code: `tracker.py`'s Linear adapter.
_Avoid_: export, dump, cache.
