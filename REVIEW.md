# Review guide

How code review judges changes in this repo. compost's review reads it on every run.

## Failure

A change that breaks behaviour, loses or leaks data, or blocks a rollback.

## Minor cap

5

## Skip

Generated, vendored, and lock files, and anything a configured linter or formatter enforces.

## Evidence

Every behaviour claim cites a file:line, not an inference from naming.

## Checks

- **transcript-untyped-entries**: Trigger: the diff changes code that reads Claude Code transcript entries (a `.jsonl` under `~/.claude/projects`, or a hook's `transcript_path`). Check: does it skip user entries nobody typed, as `stop_guard.py` does with the flags in `UNTYPED` (skill bodies, compaction summaries, sidechains) and with tool results and injected tags? Source: `UNTYPED` in `plugin/scripts/stop_guard.py`; JoshuaOliphant/claude-plugins#206, where the stop guard took entries nobody typed for the user's messages.
- **gh-origin-not-fork**: Trigger: the diff adds a `gh` call, or a new reader of `docs/agents/issue-tracker.md`, in a skill, agent, workflow, or script. Check: does it run the fork check in `plugin/skills/setup/references/issue-tracker-github.md` (or set `GH_REPO`) first, so `{owner}/{repo}` is origin and not a fork's upstream? Source: OLI-31 (54485d4, 9e9ad8e, 7ccb2e9), issues read and filed on a fork's upstream parent.
- **markdown-code-fences**: Trigger: the diff changes code that reads Markdown line by line for headings, ids, or sections (the spec placement or `REVIEW.md` checks in `plugin/workflows/review-changes.js`, the issue-body parsing behind `unfenced` in `plugin/scripts/sift.py`). Check: are lines inside ``` and ~~~ fences left out as CommonMark does, so a `# ` comment or sample output in a fence is never read as structure? Source: OLI-71 (d0955ea, cf812ab).
- **second-owner**: Trigger: the diff adds a constant, regex, state or outcome rule, wire format, or prompt rule, or imports names from another module's internals. Check: does another module already hold that decision (search for the constant, the regex, the state names, the phrase)? If one does, the diff must route both callers through one owner. A copy is acceptable only where the copies can't share code (Python and TypeScript, an agent definition and its fallback prompt), and then a test must run the same inputs through both copies. Source: the 2026-12-19 deepen pass, where all eight candidates were a second copy that had drifted: frontier and sift disagree on which Linear issues are closed (`frontier.py` `closed` vs `sift.py` `closed`, OLI-554), and `jevtools/core.py` and `hooks/skill-drift.ts` disagree on whether `http://127.1` may carry the key (OLI-549); OLI-563.
