# Limits

What holds an unattended run to the user's rules without stopping to ask: the red stop, three locks, and
allow rules narrow enough for auto mode to see the commands that matter. All of it is opt-in, per repo.
Every change goes through `${CLAUDE_PLUGIN_ROOT}/scripts/limits.py`, which edits the one entry and leaves
the rest of the file alone; the ready check's go through `ready_setup.py` beside it. Never edit a settings
file by hand here.

## Procedure

1. Run `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/limits.py report`. It changes nothing: it prints each limit's
   settled answer or what it would write, files on this machine that look like secrets, allow rules that
   are too broad, and the session's permission mode.
2. **Nobody there to answer:** stop here. Turn nothing on, write no rule, remove none. Put the report's
   lines, and `ready_setup.py report`'s, in your own report as what setup would have proposed.
3. **Offer what is unsettled, one question at a time,** in the report's order. A settled limit is not
   offered again unless the user asks for it. Apply each answer before asking the next; a `no` to a lock
   that is written takes its rules out again:
   - **The red stop:** give the report's line as it stands: what it does, the gates it would run, and what
     its eval found. Recommend it only when that line does.
     `limits.py answer red-stop yes|no`. It holds for runs that branch from the commit setup makes, since
     a run reads the switch at its base.
   - **Secrets:** a session can't read `.env` or `.env.*`. Name any tracked file the report says it would
     also cover (often `.env.example`), since runs could no longer read that either.
     `limits.py answer secrets yes|no`.
   - **CI:** a session can't edit the files that decide what CI runs. `limits.py answer ci yes|no`. When
     the report says a written lock misses CI files added since, offer those the same way.
   - **Held-back tests:** ask whether the repo has a folder of tests that runs must not edit. Don't guess
     one. `limits.py answer held-back yes --folder <folder>`, or `no`.
   - **Files that look like secrets on this machine:** one question that lists them all.
     `limits.py lock-file <path>` for each yes. These go in `.claude/settings.local.json`, never in the
     commit, because the path is this machine's own.
     An ignored folder shows as the folder, so ask what is in one with a telling name.
   - **Rules that are too broad:** for each, name the file, the rule and the command it lets through.
     Auto mode checks a command only when no allow rule already lets it run, so a rule like
     `Bash(git push:*)` hides a force-push from it. `limits.py drop '<rule>' --from committed|local|user`
     for each yes. A yes covers the file it was given for: the user's own settings reach every repo, so
     ask for that one by itself. Write no allow rule in its place.

   - **The ready check:** run `uv run ${CLAUDE_PLUGIN_ROOT}/scripts/ready_setup.py report` and give its line
     as it stands: what it adds, what a pull request then shows, and the Actions minutes a private repo would
     spend on it. `ready_setup.py answer yes|no`. It is off until a yes. On a rerun where it is on and the line
     names a newer compost, run `ready_setup.py answer yes` without asking: the yes stands, and that moves the
     job to the newer commit.

   Secrets on this machine and broad rules are asked again on a rerun while they still apply: nothing about this machine or the
   user's own settings goes into the repo to remember them by.
4. **Prove the locks** when you wrote any: `limits.py prove`. It starts one short headless session on the
   user's login with a small model, in a mode that would allow the edits, and has it try each lock: an
   edit to a real locked file, and a read of throwaway files made for it. It undoes whatever got through.
   Give the call a 300000 ms timeout, since a slow session takes minutes.
   Say which locks held. "not loaded" means the rule is written and not in force: tell the user, and don't
   count that lock. "not proven" means the session never tried, so run it once more.
5. **Close with the permission mode.** Name the one the report gives, and, unless it is `auto`, how to start
   a run in auto mode: `claude --permission-mode auto`, or Shift+Tab in an open session, and
   `claude -p --permission-mode auto "<prompt>"` for a headless one. In auto mode a classifier reads each
   command that no rule settles, which is what covers a long run's irreversible commands. compost writes no
   rule for those.

## What a lock covers

Claude Code refuses the Read and Edit tools on a locked path at any depth, build worktrees inside the repo
included, and the shell commands it can see reading or writing one (`cat`, `sed -i`). A script that opens
the file itself is not stopped: a lock guards against a mistake, not against a determined program. A lock
on one machine file covers this checkout's copy only. A deny rule wins over every allow rule and every
permission mode. To take a lock off, the user says so and you run `limits.py answer <lock> no`;
`compost:verify` lists such a change on a branch as gate drift.

A run that needs a locked file changed leaves it as it is, posts a ruling naming the change it wanted, and
`compost:finish` puts that under Risk (`compost:implement` step 9).

## The Limits section

`limits.py answer` and `ready_setup.py answer` keep it in `docs/agents/testing.md`. A limit with no line is undecided.

```markdown
## Limits

Red stop: <on | off>
Secrets lock: <written | declined>
CI lock: <written | declined>
Held-back tests lock: <written (<folder>) | declined>
Ready check: <on | declined>
```
