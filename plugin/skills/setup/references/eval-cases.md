# Eval cases

A project's eval cases are its own merged changes re-posed as tasks: start at the commit the change
landed on, give the agent the request as the issue stated it, and judge the result by the tests the
change added (held back from the agent) and the gates in `docs/agents/testing.md`.
`compost:finish` captures one after every merge it makes; `compost:experiment` runs them to compare
two compost setups on this project's work. The command line is
`uv run ${CLAUDE_PLUGIN_ROOT}/scripts/evalcases.py`; `--help` on any command lists its options.

## Where they live

Cases never go in the repository: the agent under test must not find its answer keys, and a work
repo must not gain files. Run `evalcases.py where`. It prints the store this project resolves to
(by default a directory under `~/.claude/compost-cases/`, keyed by the origin URL so every clone
and worktree shares it) and whether it is recorded. Record it with `evalcases.py where --set`, or
`--set <path>` for a location the user names, such as a checkout of a private repository so the
set survives a cloud session ending. A path inside the repository is refused.

## Backfill from past merges

Before it, when a gate needs a change's own tests (a coverage threshold), check that
`docs/agents/testing.md` has a `Held-back tests:` line ([testing](testing.md)), and add one if it
doesn't. Without it, every attempt loses the tests it wrote and fails that gate, so no case is
ever admitted.

Offer it once, after the store is recorded: "Capture eval cases from this repo's past merges?" A
yes runs these steps; a no is fine, and finish grows the set from here on.

1. **List the candidates.** `evalcases.py candidates` prints, as JSON, every change that landed on
   the default branch among the last 50 or in the last 90 days, whichever reaches further: merge
   commits, and single commits whose subject ends `(#N)`; rebase-merged pull requests leave no
   such mark and are not found. Each kept candidate has its `fix`,
   `start`, `pr`, `branch`, `subject` and the `tests` it added or changed; `skipped_changes` are
   the ones with no test changes. Report the skipped count.
2. **Fetch each request through the tracker** in `docs/agents/issue-tracker.md`. The request is the
   linked issue's body without its comments: find the issue from the branch name (an identifier
   such as `OLI-12` or `#12`) or the pull request's closing line. When no issue is reachable, use
   the pull request's description and pass `--source pr-description`; such a case always goes to
   review. Write each request to a temp file.
3. **Capture each:** `evalcases.py capture --fix <fix> --start <start> --request-file <file>
   --issue <id> --pr <n> --branch <branch>`. Exit 3 means no tests changed; exit 2 names a store
   error.
4. **Ask for a budget, then check them as a batch.** Each case's health check and controls run the
   gates in throwaway clones and cost only time. Its request-only attempt is a headless
   `claude -p` run, about $1 to $4. Ask: "Spend up to how much on the request-only attempts?" Then
   `evalcases.py check --all --budget <usd>`. Tell the user the budget is an estimated target, not
   a hard ceiling: the batch stops before the next attempt's estimate (the mean so far) would pass
   it, and caps each attempt at what is left with `--max-budget-usd`, which is Claude Code's own
   estimate and can overshoot (a custom `--agent-cmd` gets no cap). It prints the funnel: scanned,
   captured, healthy, admitted, in review, unhealthy, and the spend, split into `reported_usd`,
   `estimated_usd` (attempts stopped at their time limit report no cost and count at the mean so
   far; `attempts_cost_unknown` says how many) and `over_budget_usd`. Without a budget, run `check --all --no-attempt`: health and controls only.
5. **Hand over the review queue.** Cases in review list their flagged tests (`evalcases.py list`);
   the user rules on each with `evalcases.py review <id> --keep <test> --drop <test>`. A case in
   review with nothing flagged came from a PR description, read its answer, or failed in a way no
   test file explains; `review <id>` with no tests admits it once the user has read it.

Run the batch in the background when it is long: each case runs the full gates six times
(fix, start, bare start, three controls).

## Track releases on a schedule

A release run measures one plugin release against a pinned set of cases and appends one row to
`history.jsonl` in the store: solved rate, mean cost, mean time, the trials behind them, and what
they were measured with. Its report compares the row with the most recent row measured the same
way. A row measured another way (other cases, scorer, trial count, agent settings or model) is
named as not comparable and starts a new series.

1. **Pin the reference set.** `evalcases.py pin <case>...` records the admitted cases every
   release is measured on; `evalcases.py pinned` lists them and says whether each still matches
   the store. Cases admitted later stay out until the next pin. A pinned case that was edited,
   left the admitted state or went missing refuses the run until the set is pinned again, and
   a pin that changes the set starts a new series.
2. **Run one release by hand.** `evalcases.py release --plugin-dir <checkout>/plugin --n 3
   --budget <usd>` runs `--n` trials of each pinned case with the plugin in that checkout. Every
   trial is a headless `claude -p` run, about $1 to $4, so ask for the budget first. The checkout
   must have nothing uncommitted. A release is one commit of that checkout, so a later commit
   is measured again even when it kept the version. The budget is an estimated target, as in the
   backfill: the run stops before the trial whose estimate would pass it. How it ends:
   - It exits 0 with a row written and nothing beyond noise. A release that already has a row
     runs no trial and prints its comparison again.
   - It exits 4 with a row written and a regression: solved rate dropped, or mean cost or mean
     time rose, by more than two standard errors of the difference. The last line is
     `title: Eval regression from <old> to <new>`.
   - It exits 5 when it stopped early, with the trials saved as an incomplete run and no row
     written. Stopped for budget, that release is refused at the same budget from then on; raise
     the budget or pin fewer cases. Stopped because a trial's session broke (the agent printed no
     result line or its result says it ended in an error, as when a login or a usage limit runs
     out), the same command runs again once the agent works.
   - It exits 2 with an `error:` line when it was refused before any trial or an error stopped it
     partway, and 130 when interrupted. Either way the trials so far are saved as an incomplete
     run and no row is written.
3. **Size it.** The report only names a drop the trial count can tell from noise. Against a row
   that solved 80%, the smallest drop named is about 40 points at 15 trials, 27 at 30, 17 at 60
   and 13 at 90. Cost and time need at least two trials per case.
4. **Schedule it** as a local scheduled task in Claude Desktop (Routines, New routine, Local),
   not a remote routine: the store and the history live on this machine. Keep a clone of compost
   that nobody edits for it. The prompt names the runner by path because a scheduled task starts
   outside any skill.
   - **Instructions:** the prompt below, with the two paths and the budget filled in.
   - **Folder:** the project the pinned cases came from.
   - **Schedule:** the user's choice. The prompt pulls main first, so each firing that finds a
     new commit there pays for one run, and a firing that finds none runs no trial.
   - **Permission mode:** Auto. A classifier then reads each command no rule settles, so nothing waits
     on a prompt. Click **Run now** once to see a run through. When it asks something, answer for that
     run alone: a standing yes becomes an allow rule, and auto mode never sees what a rule already allows.

```text
Run `git -C <clone> pull --ff-only` so the clone is at the latest main. Then run
`uv run <clone>/plugin/scripts/evalcases.py release --plugin-dir <clone>/plugin --n 3 --budget <usd>`
in this folder and give its output as your last message. Then act on how it exits:
- If it exits 0, stop.
- If it exits 4, its last line is a title. Look in the tracker that docs/agents/issue-tracker.md
  names for an issue with that title. File one issue with that title and the report as its body
  unless one exists.
- If it exits 5, 2 or 130, say that no row was written and why. File nothing.
Change no code, start no skill, and run no other paid command.
```
