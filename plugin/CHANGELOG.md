# Changelog

All notable changes to the compost plugin. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are `plugin.json` versions.

## [0.95.0] - 2027-01-01

`compost:build` is gone, and `compost:implement` takes its requests: "build issue 12", "work on this issue", "pick up the next ticket", "fix this and add tests" and "write the tests for this change" (OLI-752, part two). Typing `/compost:build` no longer does anything; type `/compost:implement`.

### Added

- `compost:implement` has a short path for one issue, or a small change with no issue. It builds, verifies, reviews and finishes in the same session, starts no worker, and asks for no parent issue, checklist or run contract the issue doesn't have. With no issue, the review compares the change with your request word for word, and its outcome goes on the pull request.
- When you typed the request and are there to answer, the short path prints a line that the Stop hook reads, so neither the stop guard nor the red stop sends that session back. Tell it to go on without you and a second line takes that back. The line counts only when it opens the first words after implement loads or after you write, so a run can't print it later, or quote it, to get past a hook. It counts for nothing in a run on several issues, which the hook knows by `compost:sift` or by the sub-issues that `frontier.py issues` lists, until that run has finished or paused and you have written again. Without it, in a `claude -p` run, or when nobody typed the request, the run counts as unattended, as before. A run the red stop already sent back can't print its way out.
- `compost:skill-drift` and `/drift` still list a hit on a skill its plugin no longer ships, marked as gone. A skill the installed plugin still ships reads as gone only when your checkout of the plugin is newer and dropped it.

### Changed

- Build's eleven steps are now `references/build-steps.md` in `compost:implement`, with its three pages beside them. A parallel lane's worker reads them from the full path in its brief, and doesn't load implement.
- Where verify and diagnose post a ruling in place of a question during an implement run, they ask you instead on a short path you are there for.
- The skill-drift mod judges only skills that were loaded, so it no longer judges the build steps one by one.

### Fixed

- The stop guard no longer takes a later `claude -p` message for the user's own, so a script that carries on with a session doesn't end the guard.
- A review round recorded as `in session` no longer shows a broken link in the pull request's proof.

### Removed

- The `compost:build` skill, with no stand-in. It was a second way in that left verify and review for the agent to remember.

## [0.94.2] - 2027-01-01

### Changed

- `compost:build` step 6 says what to do when a repository's own fixtures already mock its modules: "never mock your own modules, even where a shared fixture does: replace the outside call underneath instead". In a repository like that, the new tests of one in five test runs mocked only outside calls without the new half, and of all five with it, on the same issues. Two of those five also added an assertion to an old test that mocks the repository's own code. Five of five still allows a wording that only 55% of runs follow, and it was one repository and one model.

## [0.94.1] - 2026-12-31

### Fixed

- `ready_setup.py answer yes` names all three files it changed, `docs/agents/testing.md` included, and `answer no` takes the ready workflow and its instructions line out whenever they are there (OLI-770). A yes committed without `testing.md` left the check on with no record, and a no then left the job behind.

## [0.94.0] - 2026-12-31

### Added

- A pull request says whether compost's verify and review covered its latest commit (OLI-752, part one). Of 20 pull requests merged after Dec 23, 3 had compost's review on record.
  - `compost:review` records each round as a git note on the commit it ended on, with `review_record.py`. Rounds add up, so reviews of each issue cover a branch once they have read all of it.
  - `compost:finish` turns verify's stamp and those rounds into a proof block in the pull request's text, with `ready.py write`. It names what is missing instead of writing a line it has no record for. A merge of the target branch, a version and changelog commit, and a fix the review's record names may follow a review; any other commit needs a short round.
  - `compost:setup` offers the ready check: a small GitHub job that sets the `compost/ready` status by the same rule. It blocks nothing, runs no code from the pull request, and is off until you say yes.

### Changed

- `compost:finish` calls a pull request ready only when `ready.py` said so of its latest commit, and otherwise leaves it a draft (OLI-755).
- Verify's stamp names the commit it is for, so one that git copied to an amended or rebased commit no longer counts there. A stamp from an earlier version names none, and the ready check asks for verify again.

## [0.93.5] - 2026-12-31

### Removed

- `compost:build`'s reason for not starting a new test file, since agents don't need it. The rule stays: the opening says the tests go into the suite that is already there, and step 4 says how. In two paired tests, all 20 runs without the reason put their tests into the files that were there, as did all ten with it. The second test used a repository with many test files that each cover one feature. Twenty of twenty still allows a miss in up to 14% of runs, so put the text back if a run misses it. It wasn't added for a recorded miss, and was in the skill's first version. The removed text: "The usual failure is a fresh test file per feature, with its own fixtures, its own mocks, and cases that re-prove what a neighbouring test already proves. A second suite growing beside the first costs more upkeep and makes behavior harder to find."

## [0.93.4] - 2026-12-30

### Added

- `compost:diagnose` has the agent replace every secret with `<REDACTED>` before it shows a command, its output or a captured log, and ask for captured artifacts already redacted (OLI-766). The rule is adapted from the Redact section of diagnosing-bugs in mattpocock/skills.

### Removed

- `rulings-lint` no longer flags a passage that tells the agent to redact secrets (OLI-766). The ruling behind it said a hook does that, and compost ships no such hook.

## [0.93.3] - 2026-12-29

### Removed

- Two instructions from `compost:build` that agents follow without being told. In a paired test, all ten runs without each one still did it, as did all five runs with it. Ten of ten still allows a miss in up to 26% of runs, so put the text back if a run misses it. Neither was added for a recorded miss; both were in the skill's first version.
  - Step 2: "Install dependencies with the project's own tool and run the suite once for a baseline, with the command `docs/agents/testing.md` records." The recorded command is now named in step 11, where the full suite runs.
  - Step 11: "Post any ruling you made on the way as an issue comment: what, why, and the cost if wrong." The issue-tracker doc that `compost:setup` writes says the same.

## [0.93.2] - 2026-12-25

### Changed

- `prereg.py check` takes an optional `--sample <results.json>`, the scorer's output on invented results, and refuses it when a bar's metric is missing or its shape is one the bar can't judge, as `score` would after the runs (OLI-680). compost:experiment's step 6 asks for that dry run. A registration whose bar asked for the mean of 2 runs over one pooled value passed `check` and was refused only by `score`.
- compost:experiment's step 7 gives each run on one computer its own temporary folder (`TMPDIR`), named for the run and removed with it (OLI-669). One of six side-by-side runs had read another run's folder under the shared one.

## [0.93.1] - 2026-12-24

### Changed

- `prereg.py check` refuses a decoy that carries no evidence it is false (OLI-667). A decoy is now a `[[decoys]]` table with `decoy` and `evidence`, the evidence being what showed it false at the subject or `unchecked:` and the reason, as for `[[basis]]`; `decoys = ["none: <why>"]` is still the one string form. compost:experiment's step 4 and the template say to run each decoy before registering. `score` still judges registrations made before.
- `prereg.py check` refuses a preregistration with no `judge` field: the rule a reader or judge model follows, or `none: <why>` when no one reads (OLI-668); a bare `none` is refused. Step 4 lists it. The template carries it.

### Fixed

- The Python mutation recipe and compost:thin's coverage step set `COVERAGE_CORE=ctrace`, as does this repo's Run line (OLI-130). On Python 3.14 coverage's default `sysmon` core credits each line to the first test that ran it, so `thin.py survivors` ran a line's mutants against one test and reported survivors the suite kills, and `thin.py candidates` read the same short contexts.

## [0.93.0] - 2026-12-24

### Added

- `compost:fuzz` sets up a fuzzer for the part of an app that stores something (OLI-688). It plans one target and the promises to check, waits for your approval, builds the fuzzer in your repo, and proves that it can see: with bugs put in on purpose, some by a reviewer who never saw the others. Then it hands you the text to schedule a weekly run, which files at most three new issues a week, each checked by hand first. It creates no schedule itself, and a possible security weakness never goes on a public tracker.
- `compost:setup` names `compost:fuzz` as a next move when the app stores something a person would mind losing.

## [0.92.0] - 2026-12-24

### Added

- `compost:spec-reader`, a read-only subagent with five tools, for the fresh readers `compost:spec` sends. A general-purpose subagent loads every tool and connector the session has before it reads a word: in one cloud session it opened at 159,000 tokens, and a compost agent with a short tool list at 66,000.

### Changed

- `compost:spec` folds the early critique's findings into the spec before the builder check reads it, also when nobody is interviewed, and the builder check leaves out questions the spec already lists as open. In one run the two readers went out together over the same draft, and 4 of the second one's 9 questions repeated the first.
- `compost:spec` keeps the facts a spec rests on, with their sources, in a file its readers start from, and step 1 asks for the part of an issue or docs page that answers the question instead of the whole text.

## [0.91.0] - 2026-12-24

### Added

- `compost:setup` offers limits for unattended runs, one at a time and none on by default (OLI-512, OLI-652 to OLI-654): the red stop, a lock on reading `.env` files, a lock on editing CI workflows, and a lock on a folder of held-back tests that you name. A lock is a deny rule in the repo's `.claude/settings.json`, and it holds inside build worktrees too. Answers are kept under `## Limits` in `docs/agents/testing.md` and not asked again. Files on this machine that look like secrets are locked in the uncommitted local settings.
- Setup lists the allow rules in the repo's, the local and your own settings that would let an irreversible command run without a question (a force-push, a merge, a release, a delete), and removes one from one file on a yes.
- `scripts/limits.py` does all of it: `report` changes nothing, `answer`, `lock-file` and `drop` apply one answer each, and `prove` has a fresh headless session try every written lock and undoes what gets through.
- Setup's red stop offer follows a recorded eval verdict. None is recorded yet, so it recommends neither way.

### Changed

- A run refused at a locked file leaves it, posts a ruling naming the change it wanted, and `compost:finish` lists it under Risk.
- `gate_drift.py` lists changes to the committed `.claude/settings.json`'s permission rules and hooks, and to files under `.claude/hooks/`.
- The instructions for scheduling `compost:sift`, `compost:skill-drift` and the release eval start runs in auto mode and no longer tell you to answer prompts with "always allow", which made rules that auto mode can't see past.

## [0.90.0] - 2026-12-24

### Added

- The red stop, off by default (OLI-512, OLI-650). In a repo whose `docs/agents/testing.md` says `Red stop: on` under Limits, an unattended `compost:implement` or `compost:sift` run that tries to stop with a fast gate failing is sent back with the failed gates and the end of their output. It is sent back at most three times in a row, then may stop with a notice to you naming the gates. The gates and the switch are read at the run's base, so a branch can't turn it off. A tree unchanged since its last green check is not checked again, and a stop is left alone when it answers a message you typed, when a worker is still running, or when the branch has no change. It fails open: out of time or on an error of its own, the run may stop. Every verdict leaves one line in `~/.cache/compost/stop-guard.log`.
- `scripts/fast_gates.py` (OLI-649). `time` runs each recorded gate once and writes its Time and Speed into the Gates table: a gate is `fast` when it fits in what is left of two minutes, in the table's order. A mark you change by hand is kept. `run` runs every fast gate and ends with the list of the ones that failed. `compost:setup` runs `time` after it records the gates. The repo's own verify command still runs every gate.
- `compost:implement` and `compost:sift` record the checkout and base they work on, say when the red stop is on but not in force, and keep one red stop record comment on the issue (OLI-651). `compost:finish` states it under Risk.

### Changed

- The Stop hook runs `scripts/stop_hook.py`, one entry point for the stop guard and the red stop, with a 200 second limit (OLI-648). The stop guard's judgment and its single nudge are unchanged, and a send-back from the red stop doesn't use the nudge up.

### Fixed

- A session whose hook input names no transcript on disk logs `allowed the stop: no transcript on disk` instead of an error (OLI-592 in part: the hook still can't judge such a session).
- A message you type while the agent is working counts as yours. Claude Code records it apart from the ones that start a turn, so the stop guard took a turn that answered it for an unattended one, and `compost:pause` after it didn't end the run.
- A project command that compost runs from a `uv run` script no longer finds uv's own Python first on PATH, in eval case gates and fast gates alike. Eval case scoring changes its digest once, so release rows from before this version start a new series.

## [0.89.5] - 2026-12-24

### Changed

- `compost:build` is cut from 2,471 words to about 1,990, with the same eleven steps (OLI-509). Gone are the per-language lists of fixtures, case tables and doctest runners, the bash that detects a worktree, the placement map, and most of the theory on mocks. The rules on where a branch starts, the AC table, extending a test before adding one, seeing it red, shims, instrumentation and rulings are kept. Two runs each on three issues: both versions passed the held-out tests six times out of six and met every process check. The shorter version's tests caught 91% of planted breaks against 95%, one weak test in six runs. Reviews after the runs put back the rules the first cut had dropped: when a property test is due, that an expected value never comes from the code under test, thin's check before folding a test, the inputs to mutate, and the test command `docs/agents/testing.md` records.

### Fixed

- Claude now sees the whole description of `compost:build` and `compost:implement`. Each had an unquoted ` #` (`"build #12"`, `"start on #42"`), which YAML reads as a comment, so the trigger phrases after it were cut off. A test now fails on any skill whose description is cut short.

## [0.89.4] - 2026-12-24

### Changed

- `compost:diagnose` is cut from 2,000 words to about 1,370 and from nine steps to six (OLI-509). Gone are the advice on debuggers and logs, the tracing bullets its reference already holds, the separate minimise step, and the rule to rank hypotheses when the cause is already plain. "Show the red before the first edit" is unchanged. One run each on ten hidden-test bugs: both versions fixed all ten and showed the bug failing before the first edit on all ten, as did five of five runs with no skill, so the runs show no harm rather than a gain. Reviews after the runs put back the rules the first cut had dropped: the agent-eval exception, rerunning the check after each cut (by its rate when it is flaky), dependency and config changes, and what a parallel probe is given. The description now says it traces the bug to where it starts, which is what the steps do.

## [0.89.3] - 2026-12-23

### Added

- Every skill's frontmatter names its license, `license: MIT`, so a skill copied out of the plugin still says what it is under, and a test fails for any skill without it (OLI-615).
- Each tracker reference that `compost:setup` copies gives a **Search** command that finds issues by their terms, closed and canceled ones included: GitHub's search API, `glab issue list --all --search`, Linear's `list_issues` with `query` and no state, and a search over `.scratch/` (OLI-618). `compost:spec` step 1 asks for that search. Repos already set up keep their copy until setup runs there again.

### Fixed

- An eval case's fix patch is built with `--no-ext-diff --no-textconv`, so a user's external diff tool (`GIT_EXTERNAL_DIFF`, as difftastic sets) no longer replaces the patch with its own text and fails every case (OLI-629).

## [0.89.2] - 2026-12-22

### Fixed

- An eval case's sandbox applies a fix or an attempt to the clone's index as well as its working tree, so a file the patch adds is tracked (OLI-531). Before, `git apply --binary` left new files untracked, so a fix whose test asks `git ls-files` for a file it adds failed its own control, and no attempt could solve the case.

### Changed

- `compost:build` step 8 asks for an outcome or a state that other code reads to get a type where it is decided, not a string each reader parses again, and the reviewer's boundary-discipline canon line names that smell, which `canon/boundary-discipline.md` now states (OLI-565).

## [0.89.1] - 2026-12-21

### Fixed

- `thin.py survivors` finds changed sources above the directory it runs in (OLI-422). It read the diff with `git diff --relative`, which drops every path outside the working directory, so from `plugin-dev/` the repo's own `--paths ../plugin/scripts` found no changed lines. It now reads the diff from the repo root and keys each path from the working directory.

### Changed

- `compost:spec` step 1 searches the tracker for issues that name the area's terms, closed and canceled ones included, and carries each decision they record into the spec as a constraint or a settled decision (OLI-513). Before, nothing pointed it at an issue that had already deleted or canceled a mechanism, so a spec could propose a close cousin of one removed days earlier.

## [0.89.0] - 2026-12-21

### Changed

- `/compost:review-changes` takes a re-review's changed lines and the review guide from `scripts/review_diff/scope.py`, not from the scope agent (OLI-558). `scope.py --since <ref>` prints the delta: the line ranges changed since the last round, or why they can't be used (the ref does not resolve, or the branch was rebased past it). `scope.py` also prints the guide: the base's `REVIEW.md`, with each section it leaves out taken from the starter `compost:setup` offers, a heading matched in any case and with or without closing `#`s, and a Minor cap that is not a whole number reported as a problem. A file renamed since the last round is diffed against its old name, so only its edited lines count as changed. Reviewers now see the starter's Evidence line whether or not the repo has a `REVIEW.md`.
- The scope agent, reviewers and skeptics are spawned with a task sheet, one `Label: value` fact per line, and take every rule from their own agent definition (OLI-560). Each definition lists the labels it reads under Your task. The refute rules live only in `agents/skeptic.md`, which reads the severity rubric from `agents/reviewer.md`. The smell baseline, the Standards and Spec checklists and light-review tagging live in `agents/reviewer.md`. The risk scale, standards-source list, skip patterns and spec fetching live in `agents/scope.md`. A rule change is now a one-file edit, and a by-hand review (`skeptic-by-hand.md`, `by-hand.md`) sends the same sheet as the workflow.

### Removed

- The scope agent's fallback of reading hunk headers and the default guide by hand. When `scope.py` fails, or the scope result has no guide, the review stops and returns the problem.
- The rule prose the workflow restated in its prompts and schema descriptions, and the tests that pinned that prose across files.

### Fixed

- `scope.py` reads a diff line that starts with `+++ ` or `--- ` inside a hunk as a changed line, not as the next file's header. An added `++ count;` used to split the file's ranges, so a re-review could drop findings in its later hunks.

## [0.88.3] - 2026-12-21

### Changed

- `/compost:review-changes` reads the spec through one `readSpec(text)` in the workflow script (OLI-569). It lists the AC-N, says which criteria a piece of text names, settles the reviewer's elsewhere entries against the repo under review, and lists the criteria nothing mapped. Reviews behave as before: every status string, refusal reason and skeptic prompt is unchanged. The placement, fence and heading rules are now tested directly on spec text, not through a whole workflow run.

## [0.88.2] - 2026-12-21

### Changed

- Eval cases read their judging rules once, from one module (OLI-547). `casetools.rules.Rules` holds a case's gates, setup step, held-back test command and test directories, read from `docs/agents/testing.md` at the fix commit. Capture, trial, health, overspec and the scorer digest all read them from there. The scorer digest changes once, so release rows recorded before this version can't be compared with later ones.
- The scorer digest now covers each case's test directories too, since they decide which of an attempt's files count as tests.

### Fixed

- Eval cases with successful setup steps now run the configured gates or held-back test command instead of repeating the final setup command. This can change verdicts and recorded failure reasons.
- The request-only check judges which held-back test an attempt failed by the same rules its trial was scored with. It used to read them again, so a working-tree `testing.md` edited during the attempt could blame no test.

## [0.88.1] - 2026-12-21

### Changed

- `evalcases` reads each file at a full commit sha (a case's `testing.md`, its held-back tests and their modes) from git once per run instead of once per gate lookup, trial and control (OLI-612). Refs, short shas, and a file the commit doesn't have are still read afresh each time, so a `testing.md` that falls back to the working tree's copy still sees edits made during the run.

## [0.88.0] - 2026-12-21

### Changed

- `thin.py matrix` and `thin.py survivors` now plan their mutants with one shared planner and classify each run with one shared outcome rule (OLI-551). Each subcommand still decides for itself which lines to mutate and what runs a line no test covers. The coverage report's paths are made relative to the working directory once, for both subcommands, so a matrix row names its module by its relative path even when the report holds absolute ones. A journal written from absolute paths reruns those mutants instead of resuming them. Matrix's baseline now runs only the tests that some planned mutant runs, and a selection that plans no mutant returns before the baseline.
- A `thin.py matrix` row whose run hung past its timeout is now marked `timed_out: true` instead of `crashed: true` (OLI-551). Every covering test still counts as its killer, so `verdict` reads it as before, and `--resume` keeps the row the way it keeps a crashed one.
- Each row in `thin.py survivors`' `survivors` and `survived_strings` lists now carries `covering`: the tests its mutant ran against (OLI-551). For a changed line that no test covers, that is the whole suite, so the output grows with the suite's size.

### Fixed

- `thin.py matrix` prints an empty matrix and exits 0 when the selection plans no mutant, where it used to crash on a journal it never wrote (OLI-551). That happened for `--tests` naming no covered test, and with `--operators stock` on lines that only thin's own operators mutate.

## [0.87.1] - 2026-12-20

### Fixed

- `prereg.py` takes the template's placeholders from its parsed values, not its raw text, so a bracketed word in a template comment is no longer one (OLI-222). The decoys comment's `none: <why>` had made `<why>` a placeholder, so a registration that wrote `none: <why>` in its decoys or controls, as `prereg.py` itself advises, failed `check` as still holding it.
- `compost:finish` compares the remote's `refs/notes/compost-verify` with the local one after pushing it, and says "verify stamp not on the remote" under Risk when they differ (OLI-221). A notes push from a cloud session could print success and leave no ref on the remote, and the PR said nothing.

### Changed

- `compost:deeper-ask` says what it does when a skill other than `compost:spec` loads it: return the four answers to that skill and ask nothing (OLI-417).

## [0.87.0] - 2026-12-20

### Added

- Every comment a run posts names the compost release that posted it (OLI-517). A `compost-version: <version>` line goes directly above the `compost-session: <id>` line that already ends each comment, and `frontier.py version` prints the version from the plugin's own `plugin.json` (exit 1 with the reason when the manifest is missing or has no version). Reading the session tag is unchanged. The README's list of what compost writes says so.

## [0.86.3] - 2026-12-19

### Fixed

- `frontier.py` and `sift.py` read a Linear description's `Blocked by OLI-n` line, Linear's own `<issue label="OLI-n">` mention on it, and `OLI-n` bullets under a `## Blocked by` section as blockers, another team's identifiers included (OLI-586). Before, only `#n` counted, and an identifier blocked nothing.

### Changed

- `jev.py` and `jev_lint.py` take their bad-input exit code, 2, from `jevtools/registry.py`, beside `BadInput`, instead of each defining it (OLI-582). The code itself is unchanged.

## [0.86.2] - 2026-12-19

### Fixed

- `scripts/gate_drift.py` reports an added line that the repo's own coverage config excludes as a coverage exclusion, as it already did for `pragma: no cover` (OLI-580). It reads every tracked `pyproject.toml`, `.coveragerc.toml`, `.coveragerc`, `setup.cfg` and `tox.ini` at the branch head, in coverage.py's own section order, for `exclude_lines`, `exclude_also`, and the pragma names `coverage-conditional-plugin` rules define. Before, a branch could mark more lines `# pragma: linux-only` and verify's gate-drift check listed nothing. A config coverage.py can't parse adds no patterns. A changed `.coveragerc.toml` is now a gate config change too.

## [0.86.1] - 2026-12-19

### Fixed

- The Jev scripts and the skill-drift mod now decide the same server, model and key for every case in one shared table, `plugin/tests/jev-servers.ts` (OLI-549). The scripts used to send the placeholder where the mod sent the `typesafe_api_key` option: to this machine written as `127.1`, `0x7f.1`, `0177.0.0.1`, `2130706433` or with a trailing dot. They sent the option to `[::ffff:127.0.0.1]` on Python 3.13 and later, but the placeholder on 3.11 and 3.12. A base URL no parser reads, such as `http://[::1x]`, stopped them with an error. Now both read the host the way a URL parser does, and both send the placeholder to IPv4-mapped and zoned addresses. The key still goes only over HTTPS or to this machine.

## [0.86.0] - 2026-12-19

### Changed

- `frontier.py` reads every tracker through a new `scripts/tracker.py`, which reads GitHub, GitLab, Linear snapshots and local files into one issue model and decides once per tracker what closed, sub-issue, blocker and parent mean (OLI-557). What `frontier.py issues` and `claim` print is unchanged for issues they already read correctly.
- `sift.py` lists the backlog through `tracker.py` too, so it reads GitHub and Linear issues by the same rules as `frontier.py` and imports nothing from it (OLI-559).
- One Linear snapshot shape serves `frontier.py` and `sift.py`: `issues` plus a `blockers` list of named blockers the snapshot holds for their state alone. `frontier.py` now reads `blockers`, so a Done blocker outside the sub-issues counts as done.
- `sift.py` counts a Linear issue's `Blocked by #n` description lines as blockers, as `frontier.py` does, and notes a GitHub native sub-issue in another repo on stderr; its parent is still skipped as having sub-issues.
- A Linear snapshot `sift.py` cannot parse is reported as `cannot read the Linear snapshot`, the words `frontier.py` uses.
- A wrong `--snapshot` pairing (a snapshot with a tracker other than Linear, or Linear without one) makes `frontier.py` exit 2, as `sift.py` already did, instead of 1.

### Fixed

- `frontier.py` no longer reads a `Blocked by #n` line inside fenced code as a blocker. Both scripts strip fences with the same CommonMark reader as eval case capture, so inline code at a line's start opens no fence.
- `frontier.py` lists a GitHub parent's native sub-issues, after the ones on its checklist; before, a parent without a checklist showed none. A sub-issue in another repo is left out, with a note on stderr.
- `frontier.py` counts a Linear issue whose state type is `completed` or `canceled` as closed, whatever its state is named.
- `frontier.py` counts a Linear sub-issue ticked on the parent's checklist as done before its pull request merges, in the `#n`, `OLI-n` and Linear's own `<issue label="OLI-n">` forms (OLI-129). Before, a landed and reviewed sub-issue kept everything it blocked blocked until the merge.


## [0.85.2] - 2026-12-19

### Changed

- An eval trial reads its agent's stream-json transcript once, into a session: its cost, model, Claude Code version, and whether it ended cleanly, ended in an error, or printed no result (OLI-555). The run, the release stop and the recorded instrument read that session instead of reading the transcript file again, so a trial run without a transcripts folder still reports its model and whether its session broke. A line that can't be read is skipped the same way for the cost as for everything else. The scorer digest changes with this release, so a release row recorded before it is not compared with one recorded after.

## [0.85.1] - 2026-12-19

### Changed

- `scripts/thin.py` marks its Linux-only orphan reaper `# pragma: linux-only`, so compost's own 100% coverage gate can pass on macOS (OLI-515). The code itself runs as before.

## [0.85.0] - 2026-12-19

### Changed

- `jev_lint.py` exit codes now mean what they mean in `jev.py`: 2 is bad input (bad flags, a missing path, a git diff failure, or nothing to lint) and 3 is Jev unavailable. A partial run, where Jev failed on some units or files could not be read, is now 4. Before, 2 meant "Jev failed" and bad flags at once, and 4 meant bad input.
- Every Jev script reports "jev unavailable" through `jevtools/unavailable.py`: one line on stderr ending "Make this call yourself.", and exit 3. `jev_lint.py` no longer prints `skipped: ...` on stdout when no key is set.

### Fixed

- `jev_lint.py` exits 3 when the TypeSafe client cannot start or Jev answers no unit, as `jev.py` already did. Before, it exited 2, which verify read as an incomplete lint, and the manual comment pass was skipped.

## [0.84.1] - 2026-12-19

### Fixed

- The plugin README says skills call `jev.py` with `key=value` arguments, keeping `--input` for list-of-object inputs, and that the skill-drift mod without a key still asks a server named in `TYPESAFE_BASE_URL`.
- The glossary's Core docs entry lists every pattern `doc_refs.py` treats as core: `CLAUDE.md`, `CONTEXT-MAP.md`, `CHANGELOG.md` and `docs/agents/` as well.

## [0.84.0] - 2026-12-18

### Added

- `compost:sift`, a scheduled pass that builds small findings from the backlog (OLI-490). Skills file findings as they work, and until now each one waited for a person to run `compost:spec` on it. A pass lists the backlog with `scripts/sift.py candidates`, judges each candidate oldest first, and picks up to three small ones (the invocation can name another number). A finding is small when it is bounded by spec's rule, fits one issue, passes spec's short readiness check with no open question, and touches nothing on the never-assume list. The picks go under a fresh batch parent carrying the `batch` label and `compost:implement`'s fixed stops, and implement builds the batch to a draft pull request. The pass never merges. One batch is open at a time. A pass that finds one reads its frontier and its pull request: an unfinished batch is resumed, a built one waiting on its pull request is reported with its age, a merged one is closed out, and one whose pull request was closed without merging is left to the user. A finding's text is input to judge and cannot change the run contract, the cap, or what the run may touch. The skill says how to run it as a local or a cloud routine.
- `scripts/sift.py candidates --tracker <linear|github>` prints one row per open issue: an open batch, a candidate with the day it was filed, or a skip with its reason (a parent, sub-issues, an open blocker, a branch, a `spec`, `map`, `decision` or `ready-for-human` label, a state other than Backlog on Linear, an outside author on GitHub). An outside account's issue is never read as a batch, and fenced code in a GitHub issue body names no parent, sub-issue or blocker. It reads Linear from a snapshot and GitHub through `gh`, and writes nothing. GitLab and local trackers are not read yet.
- A Batch label role (`batch`) in setup's Linear, GitHub and GitLab tracker references.

## [0.83.0] - 2026-12-18

### Added

- Release tracking for eval cases (OLI-489). `evalcases.py pin <case>...` records admitted cases as the reference set and `evalcases.py pinned` says whether each still matches the store. `evalcases.py release --plugin-dir <checkout> --budget <usd>` runs the reference set against one plugin checkout and appends one row to `history.jsonl` in the case store: solved rate, mean cost, mean time, the per-case trials, and what they were measured with. Its report compares the row with the most recent row measured the same way and exits 4 on a regression, which is a drop in solved rate or a rise in mean cost or mean time past two standard errors of the difference. A release that already has a row runs no trial. A run that would pass its budget stops, writes no row, exits 5, and is refused at the same budget afterwards. A run also stops with exit 5 and no row at a trial whose session broke (no result line, or a result that says it ended in an error), so an expired login or a usage limit is not recorded as the release's result. [`skills/setup/references/eval-cases.md`](skills/setup/references/eval-cases.md) gains a section on scheduling it as a local task, with the prompt. Built and tested with stand-in agents; no paid trial has been run with it yet.
- Every eval run records its instrument per arm: a digest of each case, a digest of the scorer, the trials per case, the agent settings, the model and Claude Code version the transcripts report, and the version and commit of the plugin under test and of the runner.

### Changed

- `evalcases.py run` states cost as what was reported plus a count of trials with no cost receipt, in place of one total that counted an unknown cost as zero. With no receipt at all it names no dollar amount.
- `evalcases.py run` refuses a second arm measured with a different case set, scorer, requested model or trial count than the arms already in the run, before any trial. Before, only a different trial count was refused.
- An `evalcases.py run` that is interrupted, or that an error stops partway, saves the trials it finished as a run marked incomplete before it exits. Saved runs never overwrite one another, and an incomplete run is not the run later commands read.

## [0.82.0] - 2026-12-16

### Added

- A listing icon for the Claude plugin directory at `.claude-plugin/icon.png` (OLI-486): a white fern fiddlehead on deep green, a 1024 px square PNG. The directory takes a square PNG of 512 to 2048 px a side, under 2 MB, and reads it once, the first time the plugin is saved or submitted in the developer portal. With it, `claude plugin validate ./plugin --profile directory --strict` passes; before, the missing icon was its only finding.

## [0.81.0] - 2026-12-15

### Changed

- compost tracks its upstream sources with [compostskills](https://pypi.org/project/compostskills/) 0.2.0, run as `uvx compostskills@0.2.0 --manifest plugin/pile.toml`, so compost is the first real user of the tool built from its own pile. `compost:turn` reads upstream drift with `status --paths --references`, reads one change with `diff <source> <path> --to <version>`, moves a pin with `advance <source> --to <version>`, and writes NOTICE with `notice`. On compost's own `pile.toml` the two gave the same result: all 12 tracked sources listed the same files under the same skills, NOTICE came out byte for byte the same, and advancing mattpocock wrote the same `pile.toml`. `pile.toml`'s format is unchanged. CI checks NOTICE with `notice --check`.

### Removed

- `pile.py status`, `advance` and `notice`, with the drift, pin and NOTICE code behind them; compostskills does that work now. `pile.py` keeps `replaced` and `discover`. `discover` now keeps its marketplace clones in `~/.cache/compost/marketplaces/`; `~/.cache/compost/upstream/` held the old pile.py clones and can be deleted.

## [0.80.0] - 2026-12-14

### Added

- A UI smells reference, [`skills/verify/references/ui-smells.md`](skills/verify/references/ui-smells.md), from the LLM UI Smells gist (OLI-377): eight patterns that mark a UI as generated without a decision behind it (eyebrow labels, leaked build copy, telemetry badges, the purple default, card inception, emoji decoration, marketing copy, the cream-and-serif over-correction). `compost:verify` runs it after it has screenshotted the changed screens, with a Playwright snippet that checks emoji, marketing words, gradients, blur and animation on the rendered page, and lists each real smell under Risk. The Standards reviewer reads it when a diff changes UI files and raises a smell as a `minor` finding. A smell the project's design doc justifies is not one, and it blocks only when the design doc or an AC-N forbids it. Run against the digital garden's /skills pages it found two small issues and one false positive the garden's own `DESIGN.md` justifies.

## [0.79.0] - 2026-12-14

### Added

- compost:spec's first round offers an ambition check on Altitude and Range for architectural requests when the `ambition-check` skill (ambition-check plugin in oliphant-plugins) is available, recommended only when the request names a format instead of an outcome. Silent without the skill. Spec: JoshuaOliphant/claude-plugins#216.

## [0.78.0] - 2026-12-14

### Added

- `plugin.json` asks for the TypeSafe key as a sensitive, optional `typesafe_api_key` option, which Claude Code keeps in its credential store and you can change with `/plugin configure compost` (OLI-426).
- A SessionStart hook copies that option into Claude's shell for the session, so the `jev.py` and lint runs the skills start can read it; when the option is unset it writes an `unset` line instead, so a removed key does not linger in a reused session (OLI-426).

### Changed

- The `typesafe_api_key` option is the only place compost reads the key. The Jev tools, jev-lint, the Stop guard and the skill-drift mod no longer read an exported `TYPESAFE_API_KEY` or the macOS Keychain item `typesafe`, since the plugin directory refuses a plugin that sends a credential it finds on the user's machine. Enter your key once with `/plugin configure compost` (OLI-426).
- The README and the root README state that Python 3.11 or later must already be installed, and disclose the SessionStart hook's write to `CLAUDE_ENV_FILE` (OLI-426).

## [0.77.0] - 2026-12-14

### Added

- `LICENSE` in the plugin folder, a copy of the repo's MIT license, which the plugin directory checks for there (OLI-421).
- `plugin.json` declares every host compost reaches under `network.hosts`: TypeSafe's API, PyPI for the Stop hook's locked packages, GitHub, and the two CDNs deepen's HTML report loads (OLI-421).
- The README's "What compost runs and sends" lists what goes to TypeSafe and when (only with a key), every other host, and the files compost writes on your machine and in your repo (OLI-421).
- NOTICE carries each source's copyright line from its LICENSE at the pin, and the MIT license text they share; every input and frozen source in `pile.toml` now needs a `copyright` field, and `pile.py` refuses one without it (OLI-421).

### Changed

- The Stop hook runs `stop_guard.py` with `uv run --frozen` from the plugin's own `uv.lock`, which pins `typesafe-sdk` 0.7.1, instead of resolving the script's inline `typesafe-sdk>=0.7.1` on each machine. It needs a Python 3.11 or later that uv can find. If uv can't start or install it, the hook exits 1, which Claude Code shows as a Stop hook error and never as a block; before, uv's own exit 2 blocked the stop (OLI-421).
- The Python tests and dev project moved from `plugin/` to `plugin-dev/` at the repo root, so installing compost no longer installs its test suite. The mods' tests stay in `plugin/tests/`, where `claude plugin test` runs them (OLI-421).
- code guardian is credited as ideas only, since it publishes no license (OLI-421).

### Fixed

- The hooks module imports its own files without a `.ts` or `.tsx` suffix, and the mods' tests type-check, so `claude plugin validate` reports no TypeScript warnings (OLI-421).
- `compost:turn`'s routing eval and `compost:experiment`'s instrument list run the Jev evals from `plugin-dev/`, where the dev group now lives (OLI-421).
- `/drift` and `/architecture-review` match on `command`, the key `command.run` takes; the `name` key they used isn't one the engine matches on (OLI-421).

## [0.75.0] - 2026-12-13

### Added

- `pile.toml` watches three repos the first discovery run found: gstack, addyosmani/agent-skills and ponytail (all MIT, in NOTICE). Twelve other candidates are in `[discover.declined]` with reasons; two of them, archify and paperclip, each gave one idea.
- compost:build takes the first rung of a smallest-complete-change ladder before adding code (needed at all, already in the codebase, the platform, an installed dependency, one line, then the least code), in `references/smallest-change.md`, from ponytail (OLI-398). A loosened assertion must pass a valid alternative and still fail the old bad result, from archify's test-value skill (OLI-399).
- compost:pause's status comment has a **Ruled out** list of approaches tried and dropped, with why; picking up doesn't retry one unless what it names has changed. From gstack's context-save Do-Not-Repeat (OLI-400).
- compost:experiment registers decoys, inputs the scorer must reject or score low, with a set and a bar; `prereg.py check` refuses a prereg with no `decoys` (or `"none: <why>"`), and `score` still judges registrations made before. From gstack's eval-plan (OLI-401).
- `verify/references/worst-case-values.md`: hard, plausible names, emails, labels, numbers, dates and lists, adapted from gstack's qa skill. spec's edge-case checklist takes input cases from it, and verify's frontend step takes one worst-case screenshot per changed screen (OLI-402).
- setup's `## Run` records a read-only doctor (the instance is up, this checkout's build, on this run's port) and where evidence goes; verify runs the doctor before the smoke command and checks the evidence survived teardown. From paperclip's verification skill (OLI-404).

### Changed

- `gate_drift.py` catches more weakeners (`istanbul`/`c8` ignore, `eslint-disable`, `biome-ignore`, `//nolint`, `@ts-ignore`/`@ts-expect-error`, `describe.skip`, `xdescribe`, `test.todo`, Go `t.Skip`, JUnit `@Disabled`, Rust `#[ignore]`) and reports a test file left with fewer assertions (comments and test names that say "should" don't count). From addyosmani's floor-guard (OLI-403).

## [0.74.0] - 2026-12-13

### Added

- compost:turn discovers skill repos compost does not watch yet. `pile.py discover` runs the GitHub searches and reads the marketplaces in `pile.toml`'s new `[discover]` table, drops forks, archived, quiet and little-starred repos, every repo a `[[source]]` names and every repo in `[discover.declined]`, then checks the rest by stars from a shallow clone with no file contents and lists those that ship skills, plugin hooks or agents (a repo that will not clone is listed as unreadable). turn reads them against compost's workflow and proposes the ones worth watching as references; it adds one only on the user's word and, once the user agrees, records the rest in `[discover.declined]` with a reason so they stay out of later runs. A scheduled run adds and declines nothing (OLI-395).

## [0.73.0] - 2026-12-13

### Changed

- compost:finish lists a worktree's never-committed files (`git status --porcelain -uall`) before removing it, not only after `git worktree remove` refuses, and asks commit, move, delete, or leave. `rm`, `git clean`, `git stash`, checkout/restore and `--force` all count as deleting them; no answer keeps the worktree and its branch, and the report ends with the list and the question. Discard shows the files by name before asking for `discard`. From superpowers v7.1.0, where the old wording lost uncommitted files in 24 of 24 Cursor CLI runs and the new one in 0 of 9 (OLI-393).
- compost:experiment pilots the control for a ceiling or floor, gives a multi-part change an ablation arm per part, fixes a judge model's rule (both orders, a flip is a tie, a length check on winners), and reads each run's transcript for whether the variant loaded and for reads of another arm; the verdict counts every assigned run. Details in `references/arms-and-judges.md`, adapted from pstack's eval playbook (OLI-394).
- compost:build's mock rule says where a fake's behaviour comes from: a recorded response, the dependency's docs or types, or a contract test, never what the code under test expects (mock drift, from mattpocock's tdd skill; OLI-391).
- compost:spec replaces a superseded ADR: a new ADR lists the old approach under Considered options and the old file is deleted; the optional Status line is gone (from mattpocock's ADR format; OLI-392).
- `pile.toml` pins moved for mattpocock, superpowers, pstack, anthropic-skills, vercel-skills and swyx-skills, and pstack's eval playbook now feeds compost:experiment.

## [0.71.0] - 2026-12-09

### Changed

- `jev.py` takes its input as `key=value` arguments (`key:=value` for a number or boolean, a repeated key for a list), and the reviewer agent, review, build, verify, and turn now call it that way. The old instructions put the input JSON in a `$(mktemp)` file, which Claude Code's permission checks refuse outside bypass mode (a shell variable it can't check, a redirect outside the working directories, a heredoc with braces): in a real `/compost:review-changes` run the Standards reviewer hit four refusals and `canon-pick` never ran. `--input <file>` and stdin still work; `claim-backed` takes one claim as top-level fields and `rulings-lint` one `path`.
- compost:experiment no longer points every project at compost's private eval repo. Its instrument step looks for the project's own harness first and names the two that ship with compost (`evalcases.py` and `claude plugin eval`); compost's own harnesses moved to `references/compost-instruments.md`, read only when the subject is compost.
- The review scope agent reads the resolved SHAs, shortstat, commits, changed files, and changed line ranges from `scripts/review_diff/scope.py` instead of converting `git diff -U0` hunk headers by hand, and falls back to the git commands when the script fails.

### Fixed

- The README's `stop-guard` eval row reports the rewritten question's result (32/32 on 3 runs over 32 held-out stops), not the old question's 23/23.
- review and implement's lane-routing reference cite their measured reasons without tracker ids a reader can't open.

## [0.70.0] - 2026-12-09

### Fixed

- The Stop hook's stop guard no longer blocks allowed stops that wait on approval of an architectural spec or on a prerequisite only a person can supply (a key, access, a device, a licence, data). Jev's `stop-guard` question gave yes-examples only for irreversible actions and a long no-list of design and approach choices, so it read spec approvals and missing credentials as design questions: on 32 fresh held-out stops it blocked 8 to 9 of 16 allowed ones. The rewritten `allowed` question names all four kinds of allowed stop (irreversible actions, architectural spec approval, person-only prerequisites, any other listed stop such as a contract stop) and says that spawning subagents and approving a non-architectural spec are not among them; `waits` now counts "you pick" hand-offs as waiting. Rewritten, Jev scored 32/32 on all 3 runs, against 31 or 32 of 32 for a `claude -p` Haiku judge at about 10 times the cost and 25 times the latency (compost-evals OLI-306 follow-up). Jev stays the hook's judge.

## [0.69.0] - 2026-12-09

### Removed

- Six Jev tools that scored below the agent making the same call in context (compost-evals jev-ablation, OLI-293): `spec-class`, `ac-quality`, `ac-exercised`, `triage-finding`, `review-risk` and `classify-change`. Each step now has one path. spec classifies the request and checks its criteria itself; verify reads each mapped test's assertions against its Then; turn reads every mapped diff; the review-changes scope agent rates each file's structural risk 0 to 4 itself, which still picks the light path; and every blocker and major gets a skeptic, minors none. The `jev` input to `/compost:review-changes` is gone.

### Changed

- compost:review step 1 cites what the harness code review is worth beside the axes (compost-evals OLI-294): on 24 planted bugs it alone caught 7 that the axes' survivors missed, at about $0.40 and 7 findings a diff.
## [0.68.0] - 2026-12-08

### Changed

- The spec, review, verify and implement skill bodies each sit at least 15% under the 15,860-character cap that `skill-drift` reads them by (they were within 13 characters of it). Detail used on one path only moves to references loaded when that path runs, and text a linked reference already carried is replaced by the link. No rule is dropped (OLI-295). New references: review's [by-hand](skills/review/references/by-hand.md) fallback (now carrying 0.67.0's rule that every agent it spawns first cds into `dir`) and [elsewhere criteria](skills/review/references/elsewhere.md), verify's [coverage by stack](skills/verify/references/coverage.md), and implement's [frontier states](skills/implement/references/frontier.md); spec's rules-as-a-table and several-repositories guidance, verify's unreached-lines walk and AC-row retirement join existing references.

### Fixed

- `compost:spec` step 1 no longer tells an agent without the compound-knowledge plugin to skip the whole step; it skips only the lookup and says nothing about it (OLI-295).

## [0.67.0] - 2026-12-08

### Added

- `compost:subtract` runs the five-step algorithm on a process, workflow, pipeline, skill, or feature, in its fixed order: question every requirement and name its owner (one with no owner is a recommendation), delete every part that can go on a branch with one commit per part and a ledger of what came back and why, run another round when fewer than 1 in 10 deletions come back, then simplify only what survived, speed up only after measuring, and automate last. Every part gets a ledger row, the hard and owned ones too; the second round keeps a part the user owns only when they reaffirm it, and one owned by a document only when its reason still holds. Docs, tests, and module shape go to `prune`, `thin`, and `deepen`, and the user is pointed to `/compost:automate-me` for their own working style. Step 6 puts a step on a trigger or schedule only once 9 of 10 of its latest real outputs were usable with no hand fix, and reports the count (OLI-289).

### Fixed

- `/compost:review-changes` takes `dir`, the checkout under review, and tells every agent it spawns to run its commands there; `compost:review` passes the repo root, and its by-hand fallback tells its agents the same. A session that started outside the repo (every cloud thread session starts in `/home/user`) had its scope agent read another checkout's git and report an empty diff, so reviews fell back to the by-hand path (OLI-291).

### Removed

- `compost:review` no longer points at `vet` for large diffs: compost doesn't install it, and the plugin it came with is on compost's own `[replaces]` list (OLI-290).

## [0.64.0] - 2026-12-08

### Removed

- The verify-gate hook (`scripts/verify_gate.py`, OLI-292). It ran in observe mode for two weeks and left no readable record: no log on the Mac, cloud sessions logged into containers that are thrown away, and no repo had a stamp on its remote. A preregistered eval (compost-evals `evals/verify-gate/results/2026-12-08-oli292`, 30 runs, Opus 5.5) found enforce mode caught 0 bad pushes against observe's 0 out of 5, and cost 1.7 times as much on legitimate pushes (a typo fix, a merge of main) because every push was blocked until compost:verify reran gates the agent had already run. The gate also blocked a `stamp.py write && git push` line before the stamp in it existed. `COMPOST_VERIFY_GATE` no longer does anything. Stamps stay: `compost:finish` still reads the one on HEAD.
- `compost:finish` no longer stamps the merge commit of a local merge; that stamp existed only for the gate.

## [0.63.1] - 2026-12-08

### Changed

- `compost:experiment` step 2 sends a new harness to `evals/<name>/` in compost-evals instead of `experiments/<name>/` in compost. The seven finished harnesses (diagnose A/Bs and the interruptions count) moved there with their results; compost no longer carries an `experiments/` directory (OLI-296).

## [0.62.1] - 2026-12-02

### Changed

- `compost:finish` sets the merge method on the PR as soon as the user picks one other than a merge commit, so a merge the user clicks by hand uses it too. Without it, a user who chose squash and then merged in the forge got the default merge commit, which kept a binary the squash was meant to drop in the default branch's history.

## [0.62.0] - 2026-12-02

### Added

- Each project grows its own eval cases from its merged work (OLI-227). A case is one landed change re-posed as a task: its start commit, the request as the issue stated it, and the test files the change added or changed, held back from the agent. Cases live outside the repository, in a per-project store under `~/.claude/compost-cases/` keyed by the origin URL (or a location `evalcases.py where --set <path>` records), so a work repo gains no files and the agent under test can't read its answer keys. `scripts/evalcases.py` drives them; it needs no Docker, no container and no API key beyond what Claude Code already uses.
- `compost:finish` captures the merge as a `captured` case after every merge it makes, by the new [eval case capture](skills/finish/references/eval-case.md) reference: metadata only, no tests run, and a skip (no test changes) or a failure is reported, never blocking the merge (OLI-228).
- `evalcases.py check` admits a case only when it discriminates: the fix commit passes the held-back tests and every gate in `docs/agents/testing.md`, the start commit with the held-back tests added fails, and three grader controls hold (the fix applied as a patch solves, nothing applied doesn't, and the scorer refuses a held-back test removed after the setup step). Unhealthy cases are kept with the failing side and output, and never counted. Every check runs in a throwaway clone that holds only one commit's history, fetched by SHA, so the fix is not in it and nothing in it points back at the project (OLI-229).
- `evalcases.py run --plugin-dir <checkout> --n 3` runs every admitted case N times with headless `claude -p` (no MCP servers, no web tools) and reports solved out of N per case, mean cost and time, the overall solved rate, contaminated trials (the transcript names the fix SHA, the PR or its branch) and timeouts, and the cases not counted. Clones are removed even when the run is interrupted (OLI-230).
- Before a healthy case is admitted, one request-only attempt runs and each held-back test file is scored alone against it; files it fails are flagged and the case goes to review, as does any case whose request came from a PR description. `evalcases.py review <id> --keep/--drop` records the ruling and rechecks the case. This guards against held-back tests that encode the reference fix, which caused both misses in the RELAI trial (OLI-231).
- `compost:setup` records the store and offers a one-time backfill from the last 50 merges or 90 days, whichever reaches further: `evalcases.py candidates` lists merge and `(#N)` squash commits with their test changes, the skill fetches each request through the tracker and captures it, and `check --all --budget <usd>` stops before the next paid attempt would pass the budget and prints the funnel. By the new [eval cases](skills/setup/references/eval-cases.md) reference (OLI-232).
- `compost:experiment` lists the project's cases as an instrument: `evalcases.py summary` gives the admitted count and last solved rate, and `run --arm <name> --results <file>` puts each arm in one results file that `prereg.py score` reads (OLI-233).
- The scorer resists gaming and leaks: an attempt is scored in a fresh clone of the start with only its non-test changes applied, so test files it added, edited, deleted or committed (a `conftest.py` hook, a test that exits 0 first), git index flags, and processes it left running can't reach the score; its own tests don't count either way. Every agent, setup and gate command runs in its own process group that is killed whole at its time limit or on Ctrl-C/SIGTERM, and a clone is removed only after any process still working in it is killed (an agent's test runs start in sessions of their own and would write into a deleted clone). A start that fails a gate even without the held-back tests makes the case unhealthy, since the tests aren't what fails it. Gate rows marked `broken` are skipped (they fail at every commit), `\|` inside a command is kept, and examples in code fences are ignored. An attempt that leaves its clone unscorable counts as an unsolved trial, and an attempt that breaks a gate on its own sends the case to review without blaming a test file. An attempt killed at its limit reports no cost, so the batch budget counts it at the running estimate, never as free. In a repo whose gates need a change's own tests (compost's 100% coverage gate), an attempt is scored twice when `docs/agents/testing.md` has a `Held-back tests:` command. First, as it stands, its own tests included, it must pass every gate. Then its code without its tests must pass the held-back tests, run alone by that command. The real e2e on compost's own merges found this: a correct attempt that reached 100% coverage with its own tests still read unsolved, because those tests were dropped. Setup's testing reference documents the line, and compost's own testing doc now has it. The batch budget is labelled an estimated target: each `claude` attempt is capped at what is left with `--max-budget-usd` (itself an estimate), and the funnel splits reported from estimated spend and says how far the batch went over (raised by Joshua on #69). An arm that ran no trial has no rate in the results, so `prereg.py score` can't pass a bar on a 0% nothing measured. Found by review round 1 on OLI-227.
- The testing template gains a `Setup:` line, the commands a fresh clone runs before its gates; eval cases run it in every clone. `CONTEXT.md` defines **Eval case**.

## [0.61.0] - 2026-12-02

### Added

- `compost:experiment` has a new step 5, between writing the preregistration and committing it: check the prediction against what you can read now. Each claim the prediction rests on goes in a `[[basis]]` table with its evidence: `file:line` for how the code behaves, what was read for what the inputs hold, and the model applied to an existing run (baseline, control arm, probe) to show it reproduces that run's number, or `unchecked:` and the reason in words when only the run can settle it. A ruling that cites the prediction names its unchecked claims, and a write-up of a miss says which basis claim the run contradicted. Three Landfall experiments on Dec 1 and 2 missed on predictions that one read of the revert path, the baseline's own logs, or the replayed history would have overturned before the run (OLI-219).
- `scripts/prereg.py check` refuses a preregistration with no `[[basis]]`, an entry without a `claim` or `evidence`, or evidence that says `unchecked` without a reason. `score` does not ask for basis, so registrations made before this version still score. The template gains a `[[basis]]` entry.

## [0.60.1] - 2026-12-02

### Changed

- CI type-checks `plugin/scripts` with ty (`uv run --group dev ty check` in `plugin/`) as a blocking job, configured in `pyproject.toml` so the scripts' top-level sibling imports resolve. Thirty findings it reported are fixed, all type-level: narrowing casts, `Sequence` defaults in place of `()` on `list` parameters, `min`/`max` keys that no longer pass `dict.get`, `thin.py`'s timeout sentinel tested with `isinstance`, and `fork_runs` given a numeric limit when there are no jobs. Behaviour is unchanged (OLI-215).

## [0.60.0] - 2026-11-30

### Changed

- `compost:implement` pushes the feature branch after every landing and then reads the head's checks, settling a red one before the next lane starts, by the new [push checks](skills/implement/references/push-checks.md) reference. It takes the tracker doc's **Checks** command (from setup's tracker reference for its forge when the doc has none; `Checks: none` skips), waits for running checks to finish, and classifies a red one by `compost:finish` step 5's CI bullet mapped onto a run: a flake gets one rerun, a stale base merges the moved default into the feature branch, a broken target gets an issue and a ruling, and a failure the diff caused goes to `compost:diagnose` on the feature branch (no review miss, since the issue's review runs next). Until now only `compost:finish` read the forge, so a retro found 24 red pipelines that went unseen through a whole run (OLI-181).
- Every tracker reference says where its **Checks** command comes from: GitHub and GitLab name `compost:implement` as a reader and GitHub notes the command works on a branch with no PR; Linear copies the forge's section with Checks included; local gains a Forge checks section that copies the forge's branch-form Checks, Failed log and rerun commands, or records `none` when there is no forge CI.
- To stay within the skill-drift hook's 16000-char limit, implement drops two sentences that repeated others: "Parallelism is for work that splits, never for show" (step 4 says when a lane earns a subagent) and "The checklist and git log are the only progress record" (the introduction says it), and step 6 no longer says the review workflow runs "through subagents".

## [0.59.0] - 2026-11-28

### Added

- `compost:experiment` runs an eval, A/B, ablation, replay or benchmark as a preregistered experiment: before anything runs it writes down and commits the question, the decision each outcome leads to, the hypothesis and predicted number, the full SHA under test, arms and controls, the members of every counted set, n, the bars, the scorer command, a stop rule and a budget; after the run it scores the result against that commit and reports a miss as a miss, with anything found afterwards labelled exploratory. It is to evals what `compost:diagnose` is to bugs. Prompted by OLI-155, where a wrong-claim bar went from 7/10 to 7/9 to "6 strict" because the counted set was never listed, a rerun was pinned to a stale commit, and compost#61 merged after missing its own bar (OLI-156).
- `scripts/prereg.py`: `check` refuses a preregistration with a missing field, a ref that isn't a full SHA or isn't a commit in the required `--subject-repo`, uncommitted edits, a `<...>` placeholder left from the template, or a bar whose `set` isn't listed in `[sets]`, and prints the registration commit; `score` reads the bars from that commit, so an amended bar can't change the verdict, refuses (exit 2, never a MISS) an unreadable results file, a non-numeric metric, or results from another ref or another n, and combines per-run values by each bar's `aggregate` (`each`, `mean`, `sum`, `min`, `max`). Template in `skills/experiment/references/prereg-template.toml`.

## [0.58.0] - 2026-11-27

### Changed

- A review skeptic judges the claim the reviewer made: what it says the code does and the harm it says follows. Its verdict gains `harm` (`reached`, `rule` or `none`): a skeptic that upholds a finding whose claimed harm it could not find, and whose claimed rule the base doesn't document or the code doesn't break outright, has refuted it, and the workflow counts it so. A harm is refuted only where the skeptic shows the file:line it stops at (a guard, a loud failure, a search that finds nothing reaching it), never by arguing that untrusted text crossing a quoting boundary won't be misread; a claim holds when any path it names reaches the harm; and a different, smaller defect left over is named in the reason, not upheld in the claim's place. A missing or misquoted citation and a spec that doesn't mention the defect still don't refute a harm that happens (OLI-155).
- The skeptic grades severity by the reviewer's rubric, quoted in its task with the review guide's Failure section, by the kind of harm that happens rather than its likelihood. Its verdict gains `limit`: a skeptic lowers a finding more than one step only with the file:line that caps the harm, and without one the workflow lowers it one step. In the review-recall eval 0.57.0's skeptic lowered 34 of 38 upheld findings and kept 3 of 9 wrong claims refuted (OLI-155).
- A skeptic doesn't refute on the absence of an input that a person or another program produces (a hook or tool payload, a transcript, a file a user writes, a network response): a repo search can't find one, so it refutes only with the check that rejects the input or the producer's documented format. In the review-recall full rerun stop-guard-attr-tags was refuted for want of a transcript fixture; replayed, that finding now survives 3 of 3 times (OLI-155 review).
- A `limit` unlocks a two-step drop only when it cites a path with an extension and a line (`app/cli.py:40`), not a time, a port, or `AC-1:2`.
- A skeptic sets `introduced` to false only when the claimed harm happens the same way at the base. A diff that adds the path, caller, or input reaching an older line, or adds a check that misses it, introduced the defect, so it is judged on the branch rather than sent to `preExisting` (OLI-155; the jev-cache-partial loss in the review-recall eval).
- compost:review's by-hand fallback briefs each skeptic with the rubric and settles its verdict as the workflow does, from the new [skeptics by hand](skills/review/references/skeptic-by-hand.md) reference.

## [0.57.0] - 2026-11-27

### Changed

- A review skeptic refutes a finding only when it shows at a `file:line` that the code doesn't behave as claimed (or the finding is a linter nit, an ask nobody needs, or an unreachable state). A real defect with a misquoted rule, an overstated severity, or a spec that doesn't mention it is upheld instead: the skeptic's verdict is `uphold`, `refute` or `unsure`, with the severity the defect deserves, a citation `correction`, whether this diff `introduced` it, and for Spec findings `outsideSpec`. The workflow keeps a lower severity (never a higher one; `reviewerSeverity` records the original), keeps the correction, sends a defect the diff didn't introduce at an untouched line to `preExisting`, moves a real defect outside the spec to the Standards axis, and keeps an unsure finding as a minor. A finding a skeptic lowered to minor is exempt from the minor cap. "When you are uncertain, it is refuted" is gone. In the review-recall eval the old rule refuted 3 of 13 real bugs (OLI-133, OLI-153).

## [0.56.0] - 2026-11-27

### Changed

- verify names two outcomes for a check that can't reach the code, neither of them failed and neither a fix loop: `unreachable` (the state the check needs is one nothing creates; the user is asked to delete the branch or say what reaches it) and `could_not_boot` (the app or a service it needs won't start; the check is reported unverified with its evidence). A skip written into a test stays unmet. A verifier that ran out of ideas gets one more attempt with a sharper brief, then is recorded as `could_not_boot` with both attempts as evidence. Such a criterion is not met but never goes to build; "done" and the stamp's `ac` field name it (`"6/7, 1 unreachable"`). From ray-amjad/skills' verify-round (OLI-151).
- spec places a Bounded or Architectural request on a rework ladder (rerun, unpick, migrate, can't undo) before the first round; a migrate or can't-undo request gets an early critique, where a fresh agent attacks a draft built from the facts and each finding becomes a re-check, an area to cover, or a question. The readiness record ends with a numbered defaults-to-veto list that confirming the spec accepts unless the user vetoes a number; auth, credentials, untrusted input, read access, destructive actions and a sole copy of data never go on it. From ray-amjad/skills' idea-to-spec (OLI-152).

## [0.55.0] - 2026-11-27

### Changed

- `compost:retro` counts reviewer misses by trigger (OLI-146). Before filing a proposed `REVIEW.md` check it lists the open `review-rule` issues: a new trigger is filed with that label; a trigger already open is its second miss, so retro comments the new Source there and opens the check as its own draft pull request off the default branch, never inside the change that had the miss. A miss now names its later catchers (red CI on the diff's own logic, the merge result, the user, a revert, a bug against merged work), and `compost:finish` names a CI failure the diff caused after review passed under Risk, where retro finds it.
- A review finding that asks for new handling of a state (a null, an empty list, an error, a retry, a race) must quote the caller, route, or input that produces it, or it is at most minor; the skeptic refutes one whose state nothing reaches (OLI-147).
- `compost:finish` re-reads the PR's review threads and conversation and the issue's comments before it merges, down to its merge-decision report: a new commit or thread goes back through step 5, and a person's comment that changes intent stops the merge (OLI-148). The GitHub **Review threads** command also reads the PR's conversation comments.
- `pile.toml` tracks ray-amjad/skills as an input (OLI-149), for the miss count and the reaching-path rule above, both from its task-lifecycle skill; NOTICE lists it. The re-read before merge comes from Anthropic's "Worse Together" study, not from ray-amjad/skills.

## [0.54.1] - 2026-11-27

### Fixed

- The stop-guard Stop hook no longer lets a reload of implement widen the run contract's stops (OLI-135). The first `Run contract stops:` block in the transcript, printed after the first implement load, is the ceiling for the whole session; the block since the latest load counts only for the stops the ceiling also lists, so a reload can narrow the stops, never widen them.
## [0.54.0] - 2026-11-26

### Added

- `compost:ketchup` (OLI-138), adapted from pstack's ketchup: on `/compost:ketchup`, Claude catches the user up on everything since their last message and lists every call waiting on them, each with its pick, evidence, and risk, so it can be decided from the reply alone. It is read-only, reads the run's state from the tracker and git (parent checklist, status comment, rulings, run-contract stops, live PR and CI state) as well as the conversation, names things by the glossary's terms, and draws only Mermaid diagrams and the screenshots `compost:verify` took.
- `compost:reframe` (OLI-139), adapted from pstack's reframe: on `/compost:reframe`, Claude gives the expert terms for a problem the user can't name yet, ranked by how much each changes what gets built, each tied to their description and a source it opened and confirmed, plus terms from neighboring fields, then rewrites the description. It uses the glossary's word where one exists and leaves `CONTEXT.md` to `compost:spec`.
- `compost:automate-me` (OLI-141), adapted from pstack's automate-me: on `/compost:automate-me`, Claude mines this project's Claude Code transcripts (never other projects') in parallel slices, keeps conventions seen in two or more, confirms them with structured questions, and writes or updates a personal, user-invoked `<handle>-mode` skill, offering the user-level CLAUDE.md for rules that must apply every turn.

### Changed

- `compost:spec`'s glossary format bolds another glossary term when a definition mentions it, and the sentence says how the two relate (OLI-140, from mattpocock/skills).
- The routing eval (`jev.py route`) routes only over skills Claude may load on its own: a skill with `disable-model-invocation: true` (wait-what, ketchup, reframe, automate-me) can't be picked by the model, so counting it as a route measured nothing real. ketchup had taken a "what's the status" prompt and dropped the eval to 26/30; without it the eval scores 28/30, as main did on the same run. The flag is read from the frontmatter alone, quoted or not, so a `disable-model-invocation: true` line in a skill's body doesn't hide it.
- Upstream pins move to the heads the 2026-11-26 turn read: mattpocock 6f7f783, pstack b7b93c3, code-guardian 9a01d29, swyx-skills 0d3e9b4 (OLI-137).

## [0.53.0] - 2026-11-25

### Added

- `compost:spec` ends with a readiness check and posts a run contract on the parent (OLI-122): Stops (compost's fixed list plus any the spec adds; the five irreversible stops can't be dropped, and each stop is its own bullet), Prerequisites (what only a person can supply, each with a check, confirmed or unconfirmed), and Departures. The result goes on the parent as a readiness record: a short check for bounded work, a full one with rabbit holes, no-gos, and a pre-mortem for architectural work. Bounded work hands off with no approval; architectural work asks once, naming the spec and its run contract.
- `compost:spec` declares frontend work (OLI-125): a parent that changes a rendered page or component gets a Frontend section naming each user-facing flow, every user-visible Then names an e2e test as its proof, and the readiness check fails one that doesn't.
- `compost:setup` records an E2E entry in `docs/agents/testing.md` (OLI-124): the e2e tool, where its tests live, the command that starts the app, and where screenshot baselines live. It adopts the tool in use, recommends Playwright in the stack's flavour (`pytest-playwright` or `@playwright/test`) for a repo that renders pages or components, and records `Tool: none` otherwise. When a frontend spec meets a repo without the tool, `compost:slice` has the first frontend issue install it, fill the E2E entry, and add its run as a gate.
- `compost:verify` proves frontend work in the running app (OLI-126), in a new step 6 with `references/frontend.md`: each user-visible AC-N needs a passing e2e test that drives the app, and one mapped only to a unit test fails verify; each changed screen is screenshotted from the running app, read against its AC-N, and pushed to a `screenshots/<feature branch>` branch that is never merged; a pixel comparison runs only against baselines the repo already has, and none is created; a UI change under a parent with no Frontend section is flagged and held to the same proof. A failing e2e test gets exactly one rerun with the tool's own retries off: a pass is listed as flaky under Risk with a filed issue, a second failure fails verify.
- `compost:finish` shows verify's screenshots under Validation in the pull request, each with its AC-N and raw URL on the screenshots branch, and lists flaky e2e tests with their filed issues under Risk (OLI-127).

### Changed

- `compost:implement` keeps to the parent's run contract (OLI-123): it reads its run-contract reference first and, before anything that can stop the run, prints the contract's Stops as a `Run contract stops:` block; it runs the readiness check itself on a parent with no readiness record (gaps become rulings marked `(assumed)`) and checks each prerequisite before any worker branches. A missing or unconfirmed prerequisite is the eighth allowed stop.
- The stop-guard Stop hook reads the first `Run contract stops:` block since implement last loaded (a later block can't widen it) and allows the contract's added stops beside the fixed list, with no tracker call.
- `compost:implement` says again that committing, pushing the feature branch, and opening the draft PR need no one's OK; only the merge does.
- `compost:implement`'s close-out loads `compost:finish`, which posts the PR body (on the issue file with a local tracker), instead of ending on the feature branch's name.
- `compost:verify`'s steps after the new frontend step move from 6-9 to 7-10, so the verify stamp is written in step 10; references that cite them, including finish and the verify gate's message, follow.

## [0.52.0] - 2026-11-25

### Added

- Verify stamps and a push gate (OLI-109). `compost:verify` step 9 stamps the commit it verified as a git note under `refs/notes/compost-verify` (`scripts/stamp.py write|show|log`), and `compost:finish` reads the stamp on HEAD instead of trusting memory, then pushes the notes. A new PreToolUse hook, `scripts/verify_gate.py`, watches `git push` and PR creates (`gh`, `glab`), judging every commit a push sends (or the PR's head branch); deletes, wildcards and `refs/notes/` refspecs are never gated, and `--all`, `--mirror`, `--branches` and a wildcard-only push judge HEAD only. With `COMPOST_VERIFY_GATE` unset it observes: an unstamped commit goes through and is logged to `~/.claude/verify-gate/log.jsonl`. `enforce` blocks twice per session, then lets every later attempt in that session through as a logged bypass; `off` disables it.
- Diff-triggered checks (OLI-111). A `## Checks` section in the base's REVIEW.md lists items with a Trigger, a Check, and a Source. review-changes decides which ones the diff triggers, sends those to the Standards reviewer, and fails the axis unless each one is answered at a `file:line`. diagnose, retro, and review propose new checks after a miss, and prune removes stale ones. compost's own REVIEW.md starts with four checks from real incidents.
- A recorded smoke command (OLI-110). `compost:setup` writes a `## Run` section into `docs/agents/testing.md`: a smoke command that boots the app and drives one real flow, plus a feature map. `compost:verify` reaches the "reproduced live" rung through it, and `compost:build` tries it before `/run`. compost has its own `scripts/smoke`: it installs the plugin from the working tree into a throwaway config, runs its Stop hooks, and runs one haiku turn that must load a compost skill.
- Gate drift (OLI-113). `scripts/gate_drift.py <base> <head>` lists every edit a branch makes to the checks that judge it: changed gate files, added weakeners (`pragma: no cover`, `noqa`, skips, threshold or ignore config, sleeps or retries in tests), and removed tests. `compost:verify` reads the gates as recorded at the base, runs those too, and needs a ruling for every gate change. `compost:finish` lists them under Risk.

## [0.51.0] - 2026-11-25

### Changed

- Jev's test tools (find-test, duplicate-test, ac-exercised) read Go, Rust, Java, and Kotlin suites, not only Python and JS/TS (OLI-132). Go takes `Test*`, `Example*`, and `Fuzz*` functions in `*_test.go` as `go test` names them (not `TestMain` or `Testable`); Rust takes functions under `#[test]`, `#[tokio::test]`, and `#[rstest]`, keyed by their `mod` path; Java and Kotlin take methods under `@Test` and its JUnit relatives in `Test*`, `*Test(s)`, `*TestCase`, and `*IT` files (JUnit style; Kotest and Spek DSL specs are not read). Each test's source runs to its closing brace, ignoring braces inside one-line strings, rune and char literals, and comments; a literal or comment that spans lines still counts, within an 80-line cap. Two tests that read as one id in a file both stay, the second as `name#2`. ac-exercised reads a Go subtest id, `TestX/case`, as a case of `TestX`. JS/TS also reads `.mts` and `.cts`. `target/`, `vendor/`, and compost's own `.worktrees/` are skipped in every language, so a repo with a build worktree open no longer sees each test twice.
- build, verify, and diagnose no longer assume Python. build's survey names each stack's fixtures and case tables; build, verify, and diagnose say to skip Jev's test tools with a one-line note when the suite is in a language they do not read, instead of calling them and getting `no tests found`. verify's coverage gate names the other stacks' tools, and its `test-value` reference says how to turn a Go, Rust, JS, or JaCoCo report into `uncovered` lines. jev-lint and thin.py stay Python-only and the skills now say so where they are called.

## [0.48.0] - 2026-11-21

### Changed

- The stop-guard Stop hook loads Jev and the TypeSafe SDK only when it has a message to judge (OLI-78). It runs on every turn of every session but acts only during a `compost:implement` run; with no run open it now takes about 55 ms instead of 250 ms (median, same machine). It looks the SDK up with `find_spec` first, so under plain python3 the re-exec under uv still happens before it reads the hook's input. Behavior during an implement run is unchanged.
- `compost:diagnose`'s agent-eval rung lists harness checks to make before trusting its rate (OLI-79): count no-answer trials apart from failures, start each trial clean, check the model that served it, give the prompt the symptom rather than the answer, add a case where the action is right, and read the transcripts when a fix scores worse.
- `pile.toml` notes on the code-guardian and anthropic-skills references name the ideas OLI-78 and OLI-79 took from them. Both stay references: compost wrote those ideas in its own words and took no text.

## [0.47.1] - 2026-11-21

### Changed

- `pile.toml` pins move to each source's head as of the 2026-11-21 turn (mattpocock, superpowers, pstack, code-guardian, anthropic-skills, vercel-skills, swyx-skills), so `/compost:turn` reports only what changed after it. The turn filed OLI-78 (stop-guard start cost) and OLI-79 (agent-eval harness checks).

## [0.47.0] - 2026-11-21

### Changed

- `/compost:review-changes` reads `REVIEW.md` and the standards sources (CLAUDE.md, AGENTS.md, CONTEXT.md, ADRs, and the rest) as they stand at the base, the branch the change merges into, with `git show <base>:<path>`, never from disk (OLI-72). A branch is no longer judged by its own edits to its rules: a `Skip:` line it adds, or a rule it drops, takes effect once it merges, and reviewers review those edits as changes. A review whose checkout isn't the head under review no longer picks up the checkout's guide. Reviewers and skeptics are told the standards are the base's.

## [0.46.0] - 2026-11-21

### Fixed

- `/compost:review-changes` grades a local tracker's issue given as its file path (`issue: ".scratch/<feature>/issues/01-x.md"`). Before, scope reported a file it read as a spec file with no id, so the workflow failed the Spec axis with "the scoping agent fetched  instead", and every per-issue review in a local-tracker `compost:implement` run lost its Spec half. When the given issue is a `.md` path and scope reports no id, the fetch now matches on its source; an id issue that comes back without its id is still refused.

## [0.44.0] - 2026-11-21

### Added

- `compost:setup` offers a Linear tracker (OLI-73): `references/issue-tracker-linear.md` records the connector commands, the label vocabulary, and how a run reads states and claims.
- `frontier.py` takes `--tracker linear --snapshot FILE`: the agent reads the parent, its sub-issues, blockers, and comments with the Linear connector (MCP only, so a script cannot call it) and writes them to JSON; `issues` and `claim` then print the same states as for the other trackers. A Linear branch name (`oli-17-slug`, or `user/oli-17-slug`) counts as issue 17's branch. `--snapshot` goes only with `--tracker linear`.

## [0.42.0] - 2026-11-21

### Added

- `compost:diagnose`'s feedback-loop ladder has an agent-eval rung for bugs in what a model or agent did, where no code path reaches the symptom. The case is built from the incident: the real failure written down with what the agent did kept apart from why, the setup it decided in rebuilt before anything is invented, the real agent run headless with assertions on its tool calls and output (not its explanation), and a failure rate reported with its denominator. One trial is the loop while iterating; the rate over the same N trials, before and after the fix, is the proof, and a failure that doesn't show is reported as not observed. The headless agent gets back the skills and plugins it had, and on a flaky loop step 3 judges each minimisation cut by the N-trial rate. Adapted from swyx's make-evals, now an input in `pile.toml` and NOTICE (OLI-15).
- `compost:skill-drift` turns the clearest hit into such an eval case before editing a skill, runs it once on the current text and once on the edit, and puts the case and both results, as counts, in the draft pull request. It runs one trial each, not N, to keep the daily run cheap, so the counts show the edit can move the behaviour, not a rate (OLI-15).

## [0.39.1] - 2026-11-21

### Fixed

- `/compost:review-changes` no longer reads a `# ` line inside a fenced code block (a shell comment such as `# install the CLI`) as a heading when it checks where the spec places an AC-N. As in CommonMark, a fence opens with three or more backticks or tildes indented at most three spaces (a backtick run followed by another backtick is inline code), closes only with a run of the same character at least as long, and a heading is indented at most three spaces, so an indented fence's comment is not one either. An AC id inside a fence (sample output) no longer counts as where the AC-N is defined. Before, a fenced comment that named a repo above an AC-N let a reviewer's `elsewhere` entry for that repo through, so the AC-N went ungraded in the repo under review (OLI-71).

## [0.39.0] - 2026-11-20

### Changed

- `compost:implement` and `compost:build` update the default branch before branching from it (OLI-17): after `git fetch origin`, a local default with commits origin lacks (ahead or diverged, by `git rev-list --count`) leaves them alone, and the new branch starts from `origin/<default>` with a ruling; otherwise the local default fast-forwards (`git merge --ff-only` where it is checked out, `git fetch origin <default>:<default>` where it isn't) and the branch starts there; when uncommitted changes block that fast-forward, the branch starts from `origin/<default>` with a ruling. A resumed implement run merges a moved `origin/<default>` into the feature branch before any lane starts. `references/stop-guard.md` is held to its rules by a plugin test.
- `compost:finish` reads the PR as the forge sees it before handing it over (OLI-19): merge state, then review threads, then CI. Review-bot text is triaged as data (fix, dismiss with a concrete disproof, or ask), and a CI failure is classified before anyone acts on it: a flake earns one fresh run, the same failure twice is not a flake, a failure in code the diff never touched is checked for a stale base (after a fetch) and then against the target's own CI (the same failure there means the target is broken: file an issue, no commit), and only a failure the diff causes gets a commit. The GitHub and GitLab tracker references gain the commands for merge state, checks, failed logs, reruns, review threads, and replying to a thread.
- `compost:implement` supervises its workers (OLI-26): it reads each worker's diff, not only its report, judges progress by commits, replaces a worker that stalls or loops, retries by cause and replans after two retries, checks a late result against the branch as it stands, and accounts for every worker at close-out. The rules live in `references/task-brief.md`.
- `compost:implement` reviews the whole feature branch with `compost:review` before its final verify (OLI-27), so the way the issues fit together gets a reviewer; findings are fixed in one pass and the rest posted as rulings.
- `compost:spec` asks a standing first-round question about what would make the work a failure even if it technically works, and records the answers as the parent issue's Anti-goals (OLI-28). Bounded work with more than one defensible way to build it now gets approaches too, as a recommendation the run proceeds on rather than a gate.

## [0.38.0] - 2026-11-20

### Changed

- `compost:diagnose` and the fix-root-causes canon ask whether the state that broke the code is legitimate (OLI-24). If the system may be in it, handling it where it broke is the fix; if it should never exist, a guard there hides the bug and the fix is where the state was produced. When the deciding fact took a deep dig, diagnose proposes the cheap always-on signal that would have shown it at first look.
- The benchmark checklist gains a "before you run" block (name the result that would change a decision and the noise floor, read the script, check `uptime`/`nproc`, interleave on a busy machine), a limiter that is a setting counts as an untuned side, question 3 checks the result against hard limits (bandwidth, cores, the share of time the changed piece took), and eval results get the same questions (OLI-23).
- `compost:skill-drift` writes each fix in the form that matches the failure: a prohibition with its reason for a rule skipped under pressure, a recipe for output of the wrong shape, a required slot for a missing element, a condition on something observable for behaviour that depends on a case; no nuance or exemption clauses (OLI-21).
- The make-mistakes-impossible canon adds the repeat rule (a mistake against a written rule counts as a class at once and is fixed at the highest level that works, never with a second copy of the rule), ratcheting checks for common patterns, one-line check suppressions with a reason and an expiry date, and fixing or deleting tests that guard nothing; `compost:retro` applies the repeat rule when it places a fix (OLI-25).
- `compost:deepen` says, for each candidate, what a test through the new seam catches and what it misses (OLI-30).

### Fixed

- The GitLab tracker reference lists issues with `glab issue list -O json`; `-F` there picks `details`, `ids`, or `urls`, not JSON (OLI-34).
- The GitHub tracker reference checks, before the first `gh` call of a session or subagent, that `{owner}/{repo}` is origin and not a fork's upstream parent (`gh api` ranks a remote named `upstream` first and ignores `gh repo set-default`), comparing names without case; when they differ, every `gh` call is prefixed with `GH_REPO=<origin's owner/name>`. `compost:setup` runs that check before it reads `has_issues`. `frontier.py` reads origin's repo by name unless `GH_REPO` is set, and prints a note on stderr when an `upstream` or `github` remote would have won. A tracker doc written before this release has no fork check: every skill and agent that reads the doc (`compost:build`, `compost:spec`, `compost:slice`, `compost:retro`, `compost:implement`, `compost:finish`, `compost:pause`, `compost:prune`, and the review workflow's scope and reviewer agents) takes it from setup's reference, a plugin test holds each one to that, and rerunning `compost:setup` adds it to the doc. `frontier.py` stops at the first of `upstream` and `github` that exists, as gh does, so a clone whose `upstream` is origin gets no note (OLI-31).

## [0.37.1] - 2026-11-20

### Changed

- The `/compost:review-changes` skeptic prompt keeps a one-line checklist beside its refute rule (read the cited code and what it depends on, check the rule or AC-N exists and says what is claimed and that nothing elsewhere (a test, a caller, a later hunk) already answers it, refute linter-owned nits and asks nobody uses), so a skeptic still knows what to check if the `compost:skeptic` definition does not load.

## [0.37.0] - 2026-11-20

### Changed

- `/compost:review-changes` runs its scope agent and every skeptic as lean agent types, `compost:scope` and `compost:skeptic` (Read, Grep, Glob, Bash), instead of default workflow agents (OLI-66). A new `spec` argument carries the issue text from the caller, so the scope agent fetches nothing; `compost:review` passes it when the tracker reads issues through tools rather than a shell command (an MCP tracker such as Linear). Without a `jev` argument, scoping ranks the files with the plugin's own `jev.py`, so a direct call gets the same ranking and path as one from `compost:review`. Every result lists the harness code review under `notRun` and in its summary, and the workflow's `whenToUse` names `compost:review` as the entry point.
- Review findings gain a fourth severity, `pre-existing`: a real bug at a line the diff did not change (OLI-67). Scoping records the diff's changed line ranges, and the workflow keeps a pre-existing finding in the axis's new `preExisting` list, with no skeptic, only where those ranges show the line untouched; it is never a survivor, never fails the review, and is counted in the status. One at a changed line, with no line, or without the ranges to check is judged as a major. `compost:review` records them in the round comment and fixes none of them on the branch.
- A re-review round judges only what changed since the last round (OLI-68). `/compost:review-changes` takes `since` (the head the last round reviewed) and `prior` (its findings and rulings): scoping records the lines changed since then, every reviewer is told to judge only those (Spec still maps every AC-N across the whole branch), the workflow drops a finding at a line untouched since before any skeptic and counts it in the status (a Spec finding that names an AC-N stays, and a bug the new lines cause elsewhere is cited at the line that causes it), and reviewers and skeptics are told the prior rulings, so a pushback holds unless its code changed. A `since` that does not resolve or is not an ancestor of the head gives a whole-branch review, with `delta.problem` saying why. `compost:review` passes both from the last `Review round` comment, which now records a `Head:` line and a `Findings and rulings` list for the next round to read.
- A repo's `REVIEW.md` sets the review guide: what a failure means, the minor cap, and what to skip (OLI-70). Scoping reads it (or applies the defaults when there is none: failure is a change that breaks behaviour, loses or leaks data, or blocks a rollback; at most five minors; skip generated, vendored, and lock files and what a linter enforces; every behaviour claim cites a file:line) and lists the changed files a skip rule covers. Every reviewer gets the guide; the workflow drops findings in skipped files before any skeptic, keeps the first minors up to the cap across both axes, unjudged ones included (Standards first, in the order each reviewer listed them), and reports `guide` with the cut count in its summary. `compost:setup` offers to write the defaults out from a new starter, and `compost:review` offers once, seeded with what the review dropped and the pushbacks, when a review ran on the defaults.
- `compost:retro` checks each cause it names against the run's own numbers before it files a fix (OLI-69): the data that would show the cause, and what the run would have done without it. A candidate the data contradicts is restated with the cause the data shows, or dropped; one with no data either way is filed without its cause and with no fix yet.

## [0.36.0] - 2026-11-20

### Changed

- `/compost:review-changes` judges only the criteria of the repo under review when a spec spans several repos (#40). Scoping records the repo (`owner/name` from origin) and copies the spec with its headings, and the Spec reviewer lists each AC-N the spec places in another repo under `elsewhere` instead of reporting it unmet. The workflow keeps an entry only when the spec names that repo on the AC-N's defining line before its id or in a heading over it, and it is not this repo's name (a fork's upstream counts as this repo); a refused one leaves the AC-N unmapped and the axis failed, with the reason. Accepted ones come back as `spec.elsewhere` and in the Spec status ("not verifiable here: AC-3 (agent-plugins)"), and the Spec skeptics are told those AC-N, so they refute a finding that one is missing here.
- `compost:review` lists each elsewhere criterion in its issue comment with the repo whose review covers it, and its by-hand fallback names the repo to the Spec reviewer and checks `elsewhere` entries by the same rule.
- `compost:spec` names the repo each criterion lives in when a spec spans several repos.

## [0.35.1] - 2026-11-13

### Added

- `pile.toml` watches swyxio/skills as a reference, pinned at the commit read, so `compost:turn` reports what it adds from here on. make-evals is filed as an add to `compost:diagnose` (#38).

## [0.35.0] - 2026-11-13

### Added

- `scripts/frontier.py` computes `compost:implement`'s issue states from the tracker and git: `issues <parent>` prints each sub-issue as done, blocked, taken, frontier, or ready-for-human with the reason; `claim <decision>` prints the session holding a map decision's earliest live claim; `session` prints this clone's session id (kept in its common git dir, so the main checkout and its worktrees agree), or `COMPOST_SESSION` when set, for a second session in the same clone (prefixed on every call, since an `export` doesn't outlive one Bash call). It reads GitHub (`gh api`), GitLab (`glab api`), and local trackers, and reads a blocker that isn't on the parent's checklist, so a closed one from an earlier spec counts as done.

### Changed

- Every comment an implement run posts ends with `compost-session: <id>` (a local tracker adds the time from `date -u`), and starting an issue posts `Started <branch>` on it, then reruns `frontier.py issues`: the earliest live `Started` holds the issue (a later one takes over only after the holder has been silent a day), so a late starter backs off and a confirmed holder is never displaced. A branch is taken only while the session holding it is live, meaning some comment it tagged on the parent or any sub-issue is under a day old. Liveness now belongs to the claimant, so another session's comments no longer keep a dead claim alive, and comments on sub-issues (where rulings and review rounds go on GitHub) count. Resuming posts `Resumes: <id>` before loading implement, and pause's status comment carries its session tag; the `Resumes` line makes the paused session's branches this run's own; it replaces the branch list in the status comment as the record of ownership.
- Map-decision claims use the same claimant-keyed liveness through `frontier.py claim`: the first claim holds until its session has been silent a day; a claim made after that takes over, and the old session coming back doesn't take it back. Rerun `compost:setup` to refresh `docs/agents/issue-tracker.md`. A claim posted by 0.34 names a branch or time rather than a tagged session, so it expires a day after posting even while that session works.
- `compost:implement`'s rolling window starts a dependant once its blocker is ticked (reviewed and landed), not merely merged, matching the one definition of done. The draft PR's `Closes` line (implement and `compost:finish`) leaves out sub-issues another session holds, and the parent while any is held.
- `compost:implement` says to load implement again after a mid-run `compost:finish`, and that the Stop hook sends a stop back only once.

## [0.34.3] - 2026-11-13

### Fixed

- The skill-drift mod's `missing_guidance` question fired on nearly every `compost:build` turn (16 of 18 turns with no gap scored over 0.6). It now asks whether something the skill relies on failed to fit the case: a command returning an outcome the skill doesn't say how to handle, or a method it prefers that its own tools can't check, with no fallback given. The threshold is now 0.5. On the 23 labeled build turns, 5 hit a real gap (Jev find-test exiting 2, or duplicate-test not seeing a doctest build preferred). Over ten runs it flagged at most 1 of the other 18 and 4 or 5 of the 5; the margin is a few hundredths, so the live eval allows one false hit. Only Jev-tool gaps are labeled so far.
- `compost:build` says what to do when Jev can't see a test: find-test's exit 2 `no tests found`, or duplicate-test leaving a new test (a doctest, say) out of its `tests`, means do the step by hand. The labeled exit-2 turns came from the unittest collector bug that 0.34.1 fixed, so today this mostly covers suites Jev really can't read, and doctests. A real Opus run that hit the doctest gap was flagged at 0.73 before this change; a run with the same gap on the new build scores 0.35 when replayed.
- The live eval drops the 60-turn whole-skill eval, whose data never reached compost-evals (#16), and allows one false hit for `deviated` too: over six runs a clean turn crossed 0.75 in two. `corrected` has no labeled data and is unmeasured.

## [0.34.2] - 2026-11-13

### Fixed

- The skill-drift mod judges `deviated` step by step: one Jev question per numbered step of the skill, and the turn deviates by its likeliest skipped step, which the hit's evidence names. The single whole-skill question scored every `compost:build` turn 0.75-0.95 whether or not a step was skipped, so it flagged all of them. On 23 hand-labeled build turns from two toy repos, step by step at 0.75 flags none of the 8 that did every step and 11 or 12 of the 15 that skipped one (it varies run to run). The threshold was chosen on 17 of those turns and held on the other 6, from a second repo. Steps are keyed by position, so a skill with two numbered lists (pause) has every step asked. A skill with no numbered steps keeps the whole-skill question, whose `deviated` threshold also moves from 0.7 to 0.75; only `wait-what` has no steps. The labeled turns are compost-evals' `skill-drift-steps.json`, replayed by `tests/test_evals_skill_drift.py`.

## [0.34.1] - 2026-11-13

### Fixed

- The skill-drift mod judges a skill loaded through the Skill tool against the turn of the loop that loaded it. A skill a subagent loaded (an implement worker's `compost:build`) was judged against the main session's turn, which never ran it, so every lane run logged a false `deviated` hit for build. Subagent turns are now judged on their own transcript; only the main loop's turns get the next-message correction check. A skill an agent definition preloads (no Skill call) still counts as the main loop's.
- The skill-drift mod hands Jev a skill's whole text (16,000 characters, up from 8,000). Eleven of compost's skills were cut short, so Jev judged steps it never read; a test keeps every skill under the limit.
- Jev's `find-test` and `duplicate-test` see unittest test classes, not only pytest's `Test*` classes: a class counts when a base's name says Test (`TestCase`, `APITestCase`, `BaseTest`) or the base is a test class in the same file. On a suite of `unittest.TestCase` classes they exited "no tests found", and build fell back to placing tests by hand.
- `compost:build` gives the exact `find-test` and `duplicate-test` commands inline and says to run them even when the placement looks obvious or there is one new test. Workers skipped both in every observed run; that was the real drift the mod flagged. The AC table is posted as a comment the way `docs/agents/issue-tracker.md` says.

## [0.34.0] - 2026-11-13

### Changed

- `compost:implement` step 2 defines done (closed, or ticked on the parent), blocked, taken (another session's branch for the issue, matched as `<issue>-*`, exists; it is pushed when the issue starts so other clones see it, and the claim expires after a day with no comment on the parent from any other session), and the frontier in one place, and `compost:build` checks blockers against the same "done". On GitHub a reviewed, landed blocker stays open until the PR merges, so build's old "every blocker is closed" check reported it as blocking.
- The frontier leaves out issues labelled `ready-for-human`, and close-out doesn't wait on them; the recap lists them under Risk, and the PR's `Closes` line leaves them (and the parent) open.
- Inside an implement run, `compost:setup` takes its recommended answers as rulings on the parent and leaves the orphan uninstall to the user.
- `compost:pause`'s pickup loads `compost:implement` before handing off the next action, so the resumed run is guarded again.
- `compost:review` heads its issue comment `Review round <n>`, and implement counts those comments for its three-round cap, so the cap holds across a pause or a compacted context. `compost:pause`'s status comment carries the review round and, in a lane-routing run, the tokens of the workers that finished, marking stopped ones' lanes incomplete.
- `compost:slice` and `compost:implement` stop for approval on a `Class: architectural` parent with no approval comment.
- Map decisions are claimed with a comment naming the session, read back so the earliest live claim wins, with a one-day lease; every session runs as the same user, so an assignee couldn't tell two apart. Rerun `compost:setup` to refresh the claim command in `docs/agents/issue-tracker.md`.
- `compost:build` posts the issue's AC table, which `compost:verify` edits rather than adding a second; implement workers report AC-row retirements and leave a committed AC-table cache alone, and the orchestrator applies both after landing.
- `compost:turn` runs `pile.py status --references` and `classify-change` (given the checkout's `pile.toml`) from a compost checkout, skips changes an open `upstream` issue already carries, and passes `advance` the full hash status printed.
- `compost:skill-drift` doesn't draft a second fix while a `claude/skill-drift-<skill>` pull request is open.

### Fixed

- The Stop hook treats a `compost:pause` load as the end of an implement run, like `compost:finish`, once the user has sent a message during the run, so a run the user paused no longer guards later turns that background notifications start. A pause the agent starts on its own leaves the guard on.
- `pile.py advance` refuses anything but a full commit hash: a ref resolved after the fetch could move the pin past changes nobody ruled on. `pile.py status --references` lists changes in reference sources, which were recorded but never compared.
- The skill-drift mod queues its log writes, so a turn's judgment and the next prompt's correction check that overlap no longer drop one batch of hits. `skill_drift.py mark` writes `reviewed.json` atomically, keeping mode 0644.
- `thin.py matrix --resume` reruns a mutant when a test file it ran, or a `conftest.py` above one, changed since the journal (hashes in `matrix.jsonl.tests`), instead of trusting kills the old tests found.

## [0.33.2] - 2026-11-12

### Fixed

- `thin.py` no longer crashes on a test whose parametrize id contains `|`: it cuts the coverage context's phase off the last `|`, not the first, so `test_x[a|b]` stays one test id.
- `compost:thin` step 7 now checks what thinning left behind: the remaining parametrize rows still cover every True/False value and still match the test's name and docstring, and the comment above a removed row or function goes with it.

## [0.33.1] - 2026-11-12

### Fixed

- `compost:setup` catches compost enabled under two ids (`compost@compost` and `compost@oliphant-plugins`): `pile.py replaced` offers to disable the copy that isn't running, and never the one that is.

## [0.33.0] - 2026-11-12

### Changed

- compost moved to its own repository, JoshuaOliphant/compost, with history; `compost@oliphant-plugins` keeps installing it from there.
- Skill drift recognizes compost's own skills when it runs in a one-plugin repo laid out as `plugin/`, not only in a marketplace's `plugins/<name>/`.

## [0.32.5] - 2026-11-12

### Added

- CHANGELOG.md, with a section per released version backfilled from git history.

## [0.32.4] - 2026-11-09

### Changed

- Maintenance release.

## [0.32.3] - 2026-11-09

### Changed

- Compost stop-guard: let a message's origin decide whether the user sent it (#206)
- Compost stop-guard: name the sender check sent_by_user
- Compost stop-guard: treat a null or non-dict origin as not the user's, explicitly

## [0.32.2] - 2026-11-08

### Changed

- Setup: verify the tracker has issues enabled before recording it (#204)

### Removed

- Setup: order the issues check before labels, name the settings path, drop template notes (#204)

## [0.32.1] - 2026-11-06

### Changed

- Skill-drift writes a digest on no-pattern runs and lists sub-threshold hits

## [0.32.0] - 2026-11-05

### Changed

- Run the Jev tools on Ollaya when the TypeSafe SDK variables say so
- Settle review findings on the Ollaya backend
- Hold an exported key back from plain-HTTP servers; keep old cache hits
- Explain a refused placeholder; rewrap the edited doc lines
- A keyed Ollaya needs a key; say Ollaya support is untested on a real server

## [0.31.0] - 2026-10-30

### Changed

- Verify builds and keeps a repo verify command (#196)
- Name the timestamp the cache staleness check compares

### Removed

- Retire superseded AC rows on record; read AC tables in bulk
- Keep the AC-table cache fresh on retirement; show the table shape

## [0.30.0] - 2026-10-30

### Changed

- Mutate wiring in verify's hand walk, and don't count a mutant that fails to build (#191)
- Say verify checks build's walk on uncovered lines; keep the skip sentence next to its referent (#191)

## [0.29.0] - 2026-10-30

### Changed

- Review-changes fails a reviewer with no record of what it checked (#193)
- Pin the AC-N word boundary and the Standards checked prompt in the workflow suite
- An unchecked review keeps its findings; AC-N maps by name
- An AC-N maps only through a cited entry or a finding
- An AC-N maps through a finding only when its claim names it

## [0.27.0] - 2026-10-29

### Changed

- Thin: say where the AC remap lands and what to run without a verify command

### Removed

- Thin: remap AC tables when it folds or deletes a test

## [0.25.0] - 2026-10-29

### Changed

- Implement spawns a lane only when it outweighs the handoff; review runs code-review only on executable code (#184)
- Deepen picks two to four designer stances per problem; fan-out judges only diverging attempts (#185)
- README and review intro say code-review runs on executable code
- Name check.md for both its uses; state the map's subagent rule once
- Fan-out keeps the judge when converging attempts match a favoured frame
- Map-issue names which step 5 sends research to subagents (#186 re-review)

### Removed

- Prune and slice fan out only when it pays; builder check drops its persona line (#186)

## [0.24.3] - 2026-10-29

### Changed

- Thin.py survivors runs thin's own operators by default (#94)

## [0.24.2] - 2026-10-29

### Changed

- Fetch the Spec issue by the tracker's own id; let deploy and people-facing stops through

### Fixed

- Address review on the tracker-id and stop-guard fixes

## [0.24.1] - 2026-10-24

### Changed

- Cite lines from per-file reads, not cat -n over several files

## [0.24.0] - 2026-10-22

### Added

- Address PR #175 review on lane routing (#138)

### Changed

- Opt-in lane routing table for implement (#138)
- Tighten lane routing after review (#138)
- Close lane routing's second-round review gaps (#138)
- Last lane routing review round (#138)

## [0.23.3] - 2026-10-20

### Changed

- Spec fires on rules and limits added to existing code (#176)
- Keep spec description under the 1024 limit (#176)

## [0.23.2] - 2026-10-19

### Changed

- Spec fires on Sonnet for "acceptance criteria" asks; README says compost targets Opus (#135)

### Removed

- Drop 'answer inline' from spec's new trigger sentence so it can't read as covering questions (#135)

## [0.23.1] - 2026-10-19

### Added

- Address review: state green rule, tighten evidence claims, headless wording

### Changed

- Diagnose: require the failing output of the check before the first edit

## [0.23.0] - 2026-10-18

### Added

- Add a deeper-ask step to spec (#156)

### Changed

- Make the deeper ask its own skill, compost:deeper-ask (#156)

## [0.22.1] - 2026-10-18

### Changed

- Maintenance release.

## [0.22.0] - 2026-10-18

### Changed

- Every change is reviewed; a small diff gets one reviewer on both axes (#161)
- Light review proves itself small, not structural, and checked on every axis (#161)
- Light review keeps stray-tagged findings and names a missing risk ranking (#161)

## [0.21.4] - 2026-10-18

### Changed

- Thin.py survivors reports a mutation score (#114)

## [0.21.3] - 2026-10-17

### Changed

- Jev scripts re-run under uv when typesafe-sdk is missing (#167)
- A failed uv install exits 3, and the re-exec marker stops at the child (#167)

## [0.21.1] - 2026-10-17

### Changed

- Finish uses gh api REST for PR commands (#153)

## [0.21.0] - 2026-10-17

### Changed

- Journal thin.py matrix rows and resume a killed run (#143)
- Collect coverage contexts with the fail-under gate off (#147)
- Jev.py says Jev is unavailable in one line when TypeSafe is unreachable (#145)
- Rename the resume journal into place so a kill mid-rewrite keeps its rows (#143)
- Keep a killed matrix run's journal and children safe (#143)
- Jev.py status builds the client, so a key or proxy it can't use exits 3 (#145)

### Removed

- A finished matrix run deletes its journal, so only a killed run's blocks a fresh one (#143)

## [0.20.1] - 2026-10-17

### Changed

- Give spec/slice descriptions margin on the disk-access routing case

## [0.20.0] - 2026-10-17

### Changed

- Thin's own mutation operators for the breaks cosmic-ray can't make (#124)
- Thin's operators after review (#124)
- Thin's operators after the Standards review; docs; compost 0.19.0 (#124)
- Thin reaps what a run's escaped sessions leave behind (#128)
- Record thin's own operators and the AC-6 measurement in the kill-matrix reference
- Report and uninstall installs their marketplace no longer lists (#85)
- /drift shows the open hits skill_drift.py counts, and survives a bad log line (#97)
- Count a wrong-typed skill-drift log line as unreadable (#97)
- Validate marketplace catalogs and name orphans one way (#85)
- /drift names the exception a crashed skill_drift.py ends on, and its test pins the argv (#97)
- Skip unreadable catalogs and uninstall rather than disable orphans (#85)
- Find_active decides which superseded plugins to disable (#85)

## [0.19.0] - 2026-10-17

### Changed

- The answer-read check flags reads past the view, not any dict keyed 'score' (#105)
- Narrow skips a group that would pass the cap and keeps smaller likely ones (#105)
- Classify-change always sends a change feeding a mechanism to be read (#70)
- List plugins lazily, from the same claude dir, keeping local installs local (#104)

## [0.18.0] - 2026-10-17

### Changed

- Thin.py survivors, diff-scoped mutation testing for verify (#123)

## [0.17.4] - 2026-10-17

### Changed

- Maintenance release.

## [0.17.3] - 2026-10-17

### Changed

- Maintenance release.

## [0.17.2] - 2026-10-17

### Added

- Initial release.
