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
