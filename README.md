# compost

One software-engineering workflow for Claude Code. You describe what you want; compost turns it
into a spec with acceptance criteria, slices that into issues in your tracker, builds each issue
with its tests fitted into the suite you already have, proves it works from fresh evidence, has
subagents review it, and hands you a draft pull request.

It was made by breaking down the best skill collections and rebuilding them into one: Matt
Pocock's skills, obra's superpowers, Lauren Tan's pstack, Imbue's blueprint, garrytan's gstack,
and more. It doesn't fork them and forget. `plugin/pile.toml` pins each upstream and records which
files fed which skill, and `compost:turn` checks them for changes worth working in.

## A run, start to finish

```
you:  let users upload a photo with a caption
```

1. **spec** interviews you, asking only the questions whose answers change what gets built, and
   posts user stories with Given/When/Then acceptance criteria (AC-1, AC-2, ...) as the parent
   issue. No code yet.
2. **slice** breaks the spec into tracer-bullet issues: each one a thin, real path through every
   layer, with its own ACs, files, interfaces, and the issues it blocks.
3. **implement** takes it from there. For each unblocked issue, in parallel where they don't
   touch, it runs:
   - its build steps in a worktree, extending the existing test an AC belongs in before adding a new one;
   - **verify**, which runs your gates, maps every AC to a test, climbs a proof ladder up to a
     real run of the change, and stamps the commit it says is done;
   - **review**, where subagents that never saw the build read the diff on two axes (Standards:
     does it follow this repo's rules; Spec: does it do what the issue asked) and a skeptic tries
     to refute every blocker and major finding before it costs you a fix.
4. **finish** tests the result against the branch it will merge into, opens or updates the draft
   PR with a recap, and merges or discards only on your word.

Each skill ends with **Next moves** naming what usually follows, so there is no state machine to
get stuck in. When the work steps sideways, Claude steps with it: a failing test goes to
**diagnose**, an interface that keeps growing goes to **deepen**.

## Why it's built this way

- **Proof over claims.** "Done" means observed working: gates green, each AC tied to a test, and
  the change exercised for real. `compost:verify` records that summary as a git note on the commit
  (`refs/notes/compost-verify`), and `finish` reads it back.
- **Review that can't grade its own homework.** Reviewers are separate subagents with no share in
  the author's context, every finding cites `file:line`, and a reviewer that cites nothing fails
  its axis instead of passing as clean. Skeptics cut the false positives.
- **Measured, not vibed.** Skill descriptions, Jev thresholds, and skill changes are checked
  against labeled eval cases. The routing eval picks the right skill for 27 to 28 of 30 real
  prompts. Experiments that decide something about compost run through `compost:experiment`, with
  the hypothesis, pass bar, and counted sets committed before the run.
- **Cheap judgments go to a cheap model.** Narrow calls over lists (which test does this AC belong
  in, which line is this finding about) go to [TypeSafe Jev](https://docs.typesafe.ai) for a
  fraction of a cent. With no key or an outage, the skill makes the call itself. Jev speeds compost
  up and never blocks it.
- **Docs that can't drift.** The core docs are the README, `AGENTS.md`, `CONTEXT.md` for domain
  vocabulary, and `docs/adr/`. Everything else is said in names, types, and tests, and
  `compost:prune` moves stray doc claims into the code.
- **Upstream stays live.** `compost:turn` diffs every source since its pin, proposes what's worth
  taking, and finds popular skill repos compost doesn't watch yet. A move of a pin is a recorded
  decision, not a silent merge.

## The skills

| | Skills |
| --- | --- |
| Main path | `setup`, `spec`, `slice`, `implement` (builds, then runs `verify` and `review`), `finish` |
| When work steps sideways | `diagnose` (bugs, before any fix), `deepen` (module and interface design), `fan-out` (competing designs or causes, tried in parallel and judged), `deeper-ask` (make a request deeper, not bigger), `pause` (stop safely, resume later) |
| Keeping the repo lean | `prune` (doc drift), `thin` (tests no mutant needs), `subtract` (question, delete, simplify, speed up, then automate) |
| Keeping the backlog moving | `sift` (on a schedule, build the small findings in the backlog to a draft PR, a few per batch) |
| Evidence | `experiment` (preregistered evals, A/Bs, ablations), `fuzz` (long made-up sequences against what the app promises, proved with planted bugs) |
| You invoke these | `ketchup` (catch me up), `wait-what` (I lost the thread), `reframe` (give me the expert words for this), `automate-me` (turn how I work into a personal mode skill) |
| Improving compost itself | `turn` (upstream changes), `retro` (file the environment fixes a session needed), `skill-drift` (turn repeated drift into skill fixes) |

[plugin/README.md](plugin/README.md) covers each skill, the Jev tools and their eval numbers, the
hooks, and the bundled browser diff review and Python semantic lint.

## Requirements

- **Claude Code**, on Opus. Skill descriptions are tuned and measured on Opus 5.5. Sonnet fires a
  skill when you name its job ("spec this out") but treats a bare feature request as a request to
  write code; on Sonnet, ask for the spec or run `/compost:spec`.
- **git** and **[uv](https://docs.astral.sh/uv/)**. The scripts run through `uv`, which fetches
  their dependencies on first use.
- **An issue tracker**: GitHub (via `gh`), GitLab, Linear (via its connector), or local files.
  `compost:setup` asks which.
- **Python 3.11 or later**, already installed where uv can find it, for the Stop hook and the Jev
  tools.
- **Optional**: a TypeSafe key, entered as the plugin's `typesafe_api_key` option when you enable
  compost or later with `/plugin configure compost`, for the Jev tools, or a local [Ollaya](https://github.com/ollaya-dev/ollaya) server instead. Without
  either, everything still works.
- **Optional**: plugin hooks modules (`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1` while they roll out)
  for the skill-drift collector and `compost:deepen`'s candidate cards. Without them, those two
  features are off and nothing else changes.

## Install

```
claude plugin marketplace add JoshuaOliphant/compost
claude plugin install compost@compost
```

For a Claude Code cloud environment, use this as the setup script. It installs compost and the
typesafe plugin, and replaces a leftover `compost@oliphant-plugins` install:

```
curl -fsSL https://raw.githubusercontent.com/JoshuaOliphant/compost/main/scripts/cloud-setup.sh | bash
```

compost is also listed in the [oliphant-plugins](https://github.com/JoshuaOliphant/claude-plugins)
marketplace as `compost@oliphant-plugins`. Install it one way, not both, or Claude sees every
skill twice.

## First run in a repo

Run `/compost:setup` once per repo. It finds what it can and confirms only the choices that
branch, then writes them to `docs/agents/`:

| File | Records |
| --- | --- |
| `issue-tracker.md` | where specs and issues go, and how to read and write them |
| `domain.md` | where the glossary and ADRs live |
| `docs.md` | which files are core docs |
| `testing.md` | test convention, the gates `verify` runs in order, the smoke command, the e2e tool |
| `observability.md` | the telemetry `diagnose` reads before it guesses |

It also offers to move `CLAUDE.md` into `AGENTS.md`, and finds collections compost replaces
(the `[replaces]` table in `pile.toml`) that are still switched on. Leaving them on gives Claude
two answers to every request, so with your yes it turns them off. Turning them off deletes
nothing.

Then ask for something. A feature request starts at `spec`; a bug starts at `diagnose`; an issue
that already exists starts at `implement`.

## Where it comes from

| Source | Role |
| --- | --- |
| [mattpocock/skills](https://github.com/mattpocock/skills), [obra/superpowers](https://github.com/obra/superpowers), [cursor/plugins](https://github.com/cursor/plugins) (pstack), [imbue-ai/blueprint](https://github.com/imbue-ai/blueprint), [ray-amjad/skills](https://github.com/ray-amjad/skills), [swyxio/skills](https://github.com/swyxio/skills), [garrytan/gstack](https://github.com/garrytan/gstack), [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills), [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) | input: text and ideas taken in, credited in [NOTICE](plugin/NOTICE) |
| [imbue-ai/code-guardian](https://github.com/imbue-ai/code-guardian) (no license, so ideas only, written independently), [anthropics/skills](https://github.com/anthropics/skills), [vercel-labs/skills](https://github.com/vercel-labs/skills) | reference: watched for ideas, nothing taken yet |
| [JoshuaOliphant/claude-plugins](https://github.com/JoshuaOliphant/claude-plugins) | frozen: the retired plugins compost replaced, and its history before it moved here |

The [upstream page](https://anoliphantneverforgets.com/skills/upstream) shows each source's pin
and every turn that moved one.

## Repo layout

```
.claude-plugin/marketplace.json   this repo is its own marketplace
plugin/                           what installs: skills, agents, hooks, workflows, canon, scripts
plugin-dev/                       the plugin's dev project and Python test suite, kept out of what installs
plugin/canon/                     short essays the skills link to: tracer bullets, deep modules, seams, ...
plugin/pile.toml                  upstream pins and which files fed which skill
scripts/                          version-bump check, cloud setup, smoke test
docs/agents/                      how the compost skills work on compost itself
```

## Development

compost is built with compost. Gates, from the repo root:

```sh
(cd plugin-dev && uv run --group dev pytest)   # plugin tooling, 100% coverage gate
uv run --group dev pytest -q                # version check and smoke script tests
uv run --group dev ruff check . && uv run --group dev ruff format --check .
scripts/smoke                               # install the working tree into a throwaway config and drive one real turn
```

Any change under `plugin/` outside its tests bumps `plugin/.claude-plugin/plugin.json` and adds a
`plugin/CHANGELOG.md` entry; CI checks both. [AGENTS.md](AGENTS.md) has the rest. Eval cases are
drawn from private work, so they live in a separate private repo.

## Read more

- [plugin/README.md](plugin/README.md): every skill, the Jev tools, hooks, and bundled tools
- [SECURITY.md](SECURITY.md): what compost trusts, what it doesn't protect you from, and how to
  report a problem
- [plugin/canon/](plugin/canon/): the essays the skills point to
- [plugin/CHANGELOG.md](plugin/CHANGELOG.md)
- [Claude Code skills](https://anoliphantneverforgets.com/skills): compost alongside the other plugins

MIT licensed.
