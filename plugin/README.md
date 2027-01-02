# compost

One software-engineering workflow for Claude Code, made by breaking down several skill collections
and rebuilding the best of each: Matt Pocock's skills, obra's superpowers, Lauren Tan's pstack,
Imbue's blueprint, and the autonomous-sdlc and stick-shift plugins it replaces, among others. Imbue's code guardian
publishes no license, so compost takes only its ideas, written independently. `NOTICE` lists the
sources compost takes text from, with their copyright lines and the MIT license they carry;
`pile.toml` records which upstream files fed which skill. compost itself is MIT (`LICENSE`).

## How it works

There is no state machine. Each skill ends with **Next moves**, naming the skills that usually
follow and when, so Claude takes the obvious path or steps sideways into diagnosis or design.
`compost:implement` writes the code: it builds, verifies, and reviews one issue, a small change nobody
filed, or every issue under a parent, with review done by subagents every time, and records its rulings
on the issue.

| Skill | When |
| --- | --- |
| `setup` | Once per repo: issue tracker, domain docs, test gates, observability stack, AGENTS.md migration |
| `spec` | A fuzzy idea becomes user stories with Given/When/Then acceptance criteria |
| `slice` | A spec becomes tracer-bullet issues in the tracker |
| `implement` | The entry point for writing code: one issue or small fix on a short path, or every issue under a parent; tests are fitted into the existing suite |
| `verify` | Before any claim of done: gates, AC-to-test map, the proof ladder |
| `review` | After verify, always: `/compost:review-changes`, plus the harness's built-in code review when the diff changes executable code, then weigh the findings |
| `finish` | Integrate: re-run on the merge target, PR recap, clean up |
| `diagnose` | Any bug or failing test, before a fix |
| `experiment` | Before an eval, A/B, ablation or replay that decides something: hypothesis, bar, counted sets, n and the commit under test, committed before the run and scored against |
| `deeper-ask` | A request made deeper, not bigger: what an expert would do, the rawest material, the tools, the independent check (spec runs it; you can too) |
| `reframe` | You can't name what you're building: the expert terms, checked sources, borrowed fields, and your description rewritten (you invoke it) |
| `deepen` | Module and interface design, refactoring for testability |
| `prune` | Docs that drifted from the code: move what's worth keeping into the code, keep only the core docs |
| `subtract` | The five-step algorithm on a process, workflow or feature, in order: question each requirement and its owner, delete (put back at least a tenth, or delete more), simplify, speed up, automate last |
| `thin` | Tests no mutant needs: find them with a kill matrix, confirm each by hand, fold or delete |
| `pause` | Stop at a safe point and pick the work back up later |
| `wait-what` | You lost the thread: Claude re-pitches it with the missing context, in glossary terms (you invoke it) |
| `ketchup` | You were away: Claude catches you up since your last message and lists every call waiting on you, each decidable from the reply (you invoke it) |
| `fan-out` | Competing designs or hypotheses, tried in parallel and judged |
| `turn` | Check the upstream sources for changes worth working in, and find popular skill repos not watched yet |
| `retro` | After a run: file the environment changes that would have made the session go better |
| `automate-me` | Turn how you work, mined from this project's sessions and confirmed with you, into a personal `<handle>-mode` skill (you invoke it) |
| `skill-drift` | Daily: turn repeated skill drift, judged by the `skill-drift` mod, into proposed skill fixes |
| `sift` | On a schedule: pick the small findings out of the backlog, group up to three under a batch parent, and build the batch to a draft PR |
| `fuzz` | For the part of an app that stores something: a fuzzer in your repo, proved with planted bugs, then the text to schedule a weekly run |

compost targets Opus. Skill descriptions are tuned and measured on Opus 5.5, where `spec` picks up
a bare feature request ("let users upload a photo with a caption") on its own. Sonnet 5.5 fires a
skill when the ask names its job ("spec this out", "turn this into acceptance criteria", "prune
the docs"), but takes a bare feature request as a request to write code, whatever the description
says. On Sonnet, ask for the spec or run `/compost:spec`.

`canon/` holds short essays on the ideas the skills lean on: tracer bullets, ubiquitous
language, deep modules, seams, expand-contract, proving it works, core docs, and more. Skills link to the
ones they use.

Work is tracked in the repo's issue tracker (GitHub by default), recorded by `compost:setup` in
`docs/agents/issue-tracker.md`. Domain vocabulary lives in `CONTEXT.md`, decisions in
`docs/adr/`. Those, the README, and `AGENTS.md` are the core docs; everything else is said in the
code, and `compost:prune` keeps it that way.

## Jev tools

Many steps in the workflow are narrow judgments over lists that code can already produce: which
existing test an acceptance criterion belongs in, which line a review finding is about, whether
an open question is worth asking. compost hands those to
[TypeSafe Jev](https://docs.typesafe.ai), which answers typed questions (Choice, Noul, Score) in a
second or two for a fraction of a cent, so the frontier model spends its tokens on the rest.

Skills call `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> key=value ...`, with
`--input <file.json>` for inputs that hold a list of objects; `jev.py list` names them all. Code gathers the candidates, Jev picks or checks, and thresholds in code decide.
Results are cached by content hash in `~/.cache/compost/`. The key is the plugin's
`typesafe_api_key` option: Claude Code asks for it when you enable compost, keeps it in its
credential store, and you can change it with `/plugin configure compost`. compost reads no other
place for it. Without one, a tool exits 3 and the skill makes the call itself, so Jev speeds
compost up and never blocks it. `jev.py status` names the model and server it will use and checks
for a key without calling the API; `compost:setup` runs it and tells you how to set one.

### Running on Ollaya instead

[Ollaya](https://github.com/ollaya-dev/ollaya) serves open decision models on your own machine
behind TypeSafe's wire format, so usually no key, no per-call cost, and no diff or transcript
leaves the machine. compost's Ollaya support is built to that wire format and tested against a
stand-in server, not yet against a real Ollaya. compost reads the TypeSafe SDK's own variables,
the ones Ollaya's docs tell you to set; the Jev tools, jev-lint, the Stop guard, and the
skill-drift mod all follow them:

```sh
ollaya pull winnow:e4b                        # or laya without an NVIDIA GPU
export TYPESAFE_BASE_URL=http://localhost:11435
export TYPESAFE_DEFAULT_MODEL=winnow:e4b      # unset, compost asks for jev-latest, which Ollaya does not serve
export NO_PROXY=localhost,127.0.0.1           # keep local requests off a system proxy
```

With `TYPESAFE_BASE_URL` pointing anywhere but `https://api.typesafe.ai`, the `typesafe_api_key`
option goes to the server you name (that is how you send one when the server sets
`OLLAYA_API_KEY`, and if the option holds your TypeSafe key, the other server sees it), but only
over HTTPS or to this machine (`localhost`, `127.0.0.0/8`, `::1`); a
plain-HTTP server elsewhere gets the placeholder `local` instead, so a keyed Ollaya on another
machine answers 401 and every step falls back until you put it behind HTTPS or tunnel it to
localhost. Answers are cached per model and server, so switching back and forth never mixes them;
TypeSafe answers cached before 0.32.0 still hit. Two things to know: the thresholds and eval
numbers below were measured on Jev, and a model whose option budget is smaller than a tool's list
(such as `laya:en`, about 125) refuses that ask, so that one step falls back to your own judgment
as it does on any outage.

| Tool | Primitive | Used by | Live eval (cases) |
| --- | --- | --- | --- |
| `find-test` | Choice + Noul | implement, diagnose | right test 33/34, extend-or-add 33/34 (34) |
| `duplicate-test` | Noul | implement | 23/23 (23 pairs) |
| `test-value` | Score | verify | 24/24 (24 uncovered blocks) |
| `claim-backed` | Noul | verify | 22/22 (22 claims) |
| `canon-pick` | Choice | reviewer | precision and recall ~0.6 (22) |
| `locate` | Choice + Noul | reviewer | anchored 17/18, absent 8/8 (26) |
| `question-value` | Score | spec | 24–25/25 (25 questions) |
| `adr-worthy` | Noul ×3 | spec, deepen, implement | 24/24 (24 rulings) |
| `route` | Choice | turn, description changes | 27-28/30 (30 real prompts, over the skills Claude may load on its own) |
| `rulings-lint` | Noul ×7 | turn, compost's own text | 10/13 violations, 2–4 false flags (36 passages, 2 of them for a redaction rule since retired) |
| `stop-guard` | Noul ×2 | Stop hook in implement runs | 32/32 on 3 runs (32 held-out stops, 16 allowed) |
| `skill-drift` mod | Noul, one per skill step +2 | every skill-using turn | implement's build steps, when they were a skill of their own, 23 labeled turns, over six runs: deviated (by step) 0-1 false hits on 8 clean turns, 11-12/15 drifting flagged; missing guidance 4-5/5 flagged, 0-1 false hits on 18; corrected unmeasured |

compost also ships the `skill-drift` mod (`hooks/skill-drift.ts`), the collector behind
`compost:skill-drift`. After each turn that loaded a skill it sends one Jev request per skill
loaded, asking for each of the skill's numbered steps whether the turn skipped it (a skill with no numbered steps gets one whole-skill question), and whether something the skill relies on failed to fit the case so the agent had to find its own way; when your next
prompt follows such a turn it sends one more per skill, asking whether you are correcting that
work. A request averages about 5,000 input tokens, a fraction of a cent. Hits go to
`~/.claude/skill-drift/`, and `/drift` lists the open ones by skill, as `scripts/skill_drift.py
summary` gives them (through `uv`), so it leaves out what `compost:skill-drift` leaves out: reviewed
hits, retired skills, and a skill's earlier versions. It never shows anything or holds a
prompt back: your prompt enters before the correction check runs, and a TypeSafe outage is
skipped. Without a key it sends TypeSafe nothing and writes nothing; a server named in
`TYPESAFE_BASE_URL` is still asked, with the placeholder key. It is an in-process hooks module, so it loads
only where Claude Code runs plugin hooks modules (`CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1` while
they roll out); without them compost works as before and the log stays empty.

The same hooks module (`hooks/compost.ts`) carries the `architecture-review` mod
(`hooks/architecture-review.tsx`). It gives `compost:deepen` an `architecture_review` tool that
draws the deepening candidates as cards in a pane, top recommendation first. Each card has an
Explore button that sends the pick as a message from compost (never as your own words, since the
candidate names are model-written), and an Explore in new session button that starts a background
session (`claude --bg`, in read-only plan mode) running `compost:deepen` on that candidate,
quoting the card as data to verify; the toast names the session for `claude attach`. `/architecture-review` reopens the last
set. It does not call any outside service. Without hooks modules, deepen gives the candidates in
the conversation only.

`compost:verify` stamps the commit it says done on: a git note under `refs/notes/compost-verify`
holding its summary (`scripts/stamp.py`; `show <rev>` prints it or `none`, `log <range>` lists a
range). `compost:finish` reads the stamp on HEAD and pushes the notes after the branch.

A pull request is ready when verify and review covered its latest commit. `compost:review` records each
round in a git note of its own (`scripts/review_record.py`), and `compost:finish` turns both notes into a
proof block in the pull request's text (`scripts/ready.py`), which also says what came after the review. A
repo can turn on the ready check in `compost:setup`: a small GitHub job (`scripts/ready_job.py`) that compares
the block with the latest commit and sets a `compost/ready` status. It blocks nothing. The rule is in
`scripts/ready_rule.py` alone.

Thresholds were chosen from the same labeled cases they are measured on, so treat the numbers as
upper bounds until the tools have run on real work. The labeled cases are drawn from private
projects and sessions, so they live in a separate private repo, `compost-evals`. With a checkout,
`COMPOST_EVALS=<checkout>/evals uv run --group dev pytest -m jev`, from `plugin-dev`, re-runs every eval against the
live API for a few cents; without one, those tests skip.

## Diff review and lint

Two tools that used to be their own plugins ship inside compost now:

- **Browser diff review** (`scripts/review_diff/`, formerly review-diff). When you want to read a
  change yourself, `compost:review` opens the diff in a local, self-contained page for inline,
  merge-request style comments and works through what you submit. Stdlib only. See
  [review-diff](skills/review/references/review-diff.md).
- **Semantic lint for Python** (`scripts/lint/`, formerly jev-lint). Plain-language rules judged by
  Jev: narrating comments, silent failures, I/O mixed with logic, misleading docstrings, secrets in
  logs, test smells, weakened tests, and symptom workarounds in a diff. `compost:verify` runs it on
  the branch; it finds the key the same way `jev.py` does and exits 3 without one. See
  [jev-lint](skills/verify/references/jev-lint.md) for the rules and their measured precision.

## What compost runs and sends

compost sends nothing to an outside service until you give it a TypeSafe key. This is everything
it reaches and keeps.

- **TypeSafe Jev** (`api.typesafe.ai`, or the server `TYPESAFE_BASE_URL` names), only with a key in
  the `typesafe_api_key` option:
  - `jev.py` calls from the skills send what that step gathered: test names and bodies, review
    findings, draft spec questions, diff hunks.
  - The Stop hook, during a `compost:implement` run only, sends Claude's final message and the run
    contract's stops.
  - The skill-drift mod, after each turn that loaded a skill, sends the skill's text and that turn's
    trace (your prompt, Claude's messages, each tool call's input cut to 300 characters and result to
    400), about 5,000 tokens a turn, and your next message for the correction check.
  - TypeSafe's own retention of what it receives is set by TypeSafe.
- **Python packages** (`pypi.org`, `files.pythonhosted.org`): the Stop hook runs
  `scripts/stop_hook.py` with `uv run --frozen` against this folder's `uv.lock`, so its first run
  downloads the locked packages (typesafe-sdk and its dependencies) into uv's cache. It reads no
  uv config file, so index and certificate
  settings have to come from uv's environment variables. If uv can't start or install them, the hook
  exits 1: Claude Code shows a Stop hook error and the stop goes ahead. Skills run `jev.py` and the
  lint scripts with `uv run`, which installs typesafe-sdk 0.7.1 or later from each script's own
  header, not from the lock. `compost:turn` runs compostskills with `uvx compostskills@0.2.0`,
  which downloads that release into uv's cache on first use.
- **Python 3.11 or later must already be installed.** uv finds it; compost does not install
  Python, and without it the Stop hook exits 1 as above and the Jev tools exit 3.
- **GitHub** (`github.com`, `api.github.com`, `raw.githubusercontent.com`): with a GitHub tracker,
  skills run `git` and `gh` against your repo; verify links the screenshots it pushes to a branch of
  your repo; `compost:turn` copies the upstream repos listed in `pile.toml` through compostskills,
  and clones the marketplaces and candidate repos discovery reads.
- **The ready check's job** (`codeload.github.com`), only in a repo where you said yes to it in
  `compost:setup`: it runs on GitHub, not on your machine, downloads compost at one pinned commit, and may
  read pull requests and set commit statuses, and nothing else. It runs no code from the pull request.
- **Your repo's own gates**, only where the repo turned the red stop on (`Red stop: on` in its
  `docs/agents/testing.md`, off by default): when an unattended `compost:implement` or `compost:sift` run
  tries to stop, the Stop hook runs the commands that file marks `fast`, as it stood at the run's base,
  in the run's checkout, for two minutes at most. They run outside Claude Code's permission rules, as
  every hook does, and without your TypeSafe key.
- **CDNs** (`cdn.tailwindcss.com`, `cdn.jsdelivr.net`): the HTML report `compost:deepen` writes loads
  Tailwind and Mermaid from them when you open it in a browser.
- **Your machine only**: the diff review page serves on `localhost`, and the architecture-review
  pane starts a background `claude` session when you pick a candidate.
- **One headless Claude session**, only when `compost:setup` proves a lock you said yes to: `claude -p` on your
  own login, with Haiku, tries to edit a locked file and read a throwaway one, and setup undoes what gets through.

What it writes on your machine and in your repo:

- `~/.cache/compost/`: Jev answers cached by content hash; `stop-guard.log`, one line each time
  the Stop hook allows a stop after an error of its own, and one for each verdict of the red stop;
  `red-stop/`, what the red stop remembers about each Claude session and where its run works; and the
  marketplace and candidate clones `compost:turn`'s discovery reads.
- `~/.compostskills/` (or `$COMPOSTSKILLS_HOME`): compostskills' copies of the upstream repos
  `compost:turn` checks for upstream drift.
- `~/.claude/skill-drift/`: skill-drift hits, one JSONL file per day and session, with the evidence.
- Claude's shell environment for the session: when the `typesafe_api_key` option is set, a
  SessionStart hook appends one `export` line holding it to the file Claude Code names in
  `CLAUDE_ENV_FILE`, so the `jev.py` and lint runs the skills start can read it. Claude Code gives
  the option to hooks but not to the commands Claude runs. Without the option, the hook appends an
  `unset` line instead, so a key you removed does not linger in a reused session.
- `~/.claude/compost-cases/` (or `COMPOST_CASES_HOME`): eval cases, only once you capture them in
  `compost:setup`'s eval-cases step; they stay out of your repo.
- `.claude/settings.json` in your repo (deny rules), `.claude/settings.local.json` (deny rules for secret files on
  this machine, with a line in `.git/info/exclude` when git doesn't ignore it yet), and one allow rule less in
  whichever settings file you name, your own `~/.claude/settings.json` included: each only on your yes to that
  one, in `compost:setup`'s limits step.
- `compost-session` in your repo's git directory: the id `compost:implement` gives the clone, made
  once.
- The OS temp directory: the diff review page's comments under `diff-review/`, `compost:deepen`'s
  HTML report, and the scratch files of `compost:thin` and mutation runs.
- `refs/notes/compost-verify`: verify's stamps as git notes; `compost:finish` pushes them with the
  branch. `refs/notes/compost-review`: review's rounds, which stay in your clone.
- `.github/workflows/compost-ready.yml` and one line in your instructions file, only on your yes to the ready
  check.
- Issues, comments and draft PRs in your tracker, which the skills post as the work goes. Each
  comment a run posts ends with two lines: `compost-version: <version>`, the installed compost
  release, and `compost-session: <id>`.

## Install

```
/plugin marketplace add JoshuaOliphant/compost
/plugin install compost@compost
```

It is also listed in the oliphant-plugins marketplace as `compost@oliphant-plugins`; install one, not both.

Then run `/compost:setup` in each repo.

compost replaces several collections that cover the same stages, listed in the `[replaces]` table
of `pile.toml`. Leaving them on gives Claude two answers to every request, so setup finds the ones
still active on the machine and, with your yes, turns them off: it disables their plugins and sets
their personal and skills-CLI skills to `"off"` under `skillOverrides` in `~/.claude/settings.json`.
Plugins synced from claude.ai have to be turned off there. Turning these off deletes nothing, so
turning one back on is a settings change. Setup also lists installs their marketplace no longer
lists and, with a separate yes, uninstalls them, keeping their data. That cannot be undone, since
the marketplace no longer offers them. To check a machine directly:
`uv run scripts/pile.py replaced [--apply [--keep-orphans]]`.

## Development

The tests and dev tools live in `plugin-dev/` beside this folder, so installing the plugin installs
only what runs. From `plugin-dev` (the 100% coverage gate applies when pytest runs from there):

```sh
uv run --group dev pytest        # tooling tests (100% coverage) and checks on the shipped files
```

The mods' own tests stay in `tests/` here, since `claude plugin test` runs them from inside the
plugin. [compostskills](https://pypi.org/project/compostskills/) tracks the upstream sources in
`pile.toml` and writes NOTICE, through uv with nothing to install. From the repo root:

```sh
uvx compostskills@0.2.0 --manifest plugin/pile.toml status --paths --references  # upstream changes since each pin
uvx compostskills@0.2.0 --manifest plugin/pile.toml notice --check               # NOTICE matches pile.toml
uv run plugin/scripts/pile.py discover  # popular skill repos pile.toml does not track (needs gh)
```
