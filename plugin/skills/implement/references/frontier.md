# Frontier states

What `frontier.py issues` prints for each sub-issue, for `compost:implement` step 2. These
definitions are the only ones; `compost:build` and `compost:pause` use them too.

- **Session id:** `frontier.py session`, kept in the clone's git dir so it survives
  compaction; a second session in the clone prefixes each `frontier.py` call with
  `COMPOST_SESSION=<new id>` (an `export` dies with its Bash call) and tags with it. End every
  comment the run posts, yours and workers', with `compost-session: <id>` (a local
  tracker adds the time from `date -u +%Y-%m-%dT%H:%M:%SZ`), since every session posts as the
  same user.
- **Done:** closed, or ticked on the parent's checklist. A remote tracker closes an issue only
  when its PR merges, so in a run done means ticked: reviewed and landed (step 7).
- **Blocked:** an issue on its "Blocked by" lines is not done; ignore the forge's dependency
  count.
- **Taken:** a remote branch `<issue>-*` exists and another live session holds it. The holder
  is the session on the earliest `Started <branch>` comment (step 4), unless it had been
  silent a day when a later one was posted; a session is live while some comment it tagged,
  on the parent or any sub-issue, is under a day old. Take over an expired or unclaimed
  branch from its head and post your own `Started`. Your sessions are your id plus those on
  `Resumes: <id>` lines you tagged (`compost:pause` step 5). A run that tags nothing for a day
  loses its claims, so a long lane posts progress.
- **Frontier:** open and not done, blocked, or taken, and not labelled `ready-for-human` (work
  only a person can do; list those under Risk in the close-out recap).
