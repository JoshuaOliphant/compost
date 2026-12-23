# Issue tracker: local markdown

Specs, slices, and maps for this repo live as markdown files under `.scratch/`.

## Layout

- One directory per feature: `.scratch/<feature-slug>/`.
- The spec (the parent issue) is `.scratch/<feature-slug>/spec.md`.
- Each slice is one file, `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` in
  dependency order. Never one combined file.
- A `Status:` line under each file's title holds its label from the table below, or `closed`.
- Blocking is a `Blocked by: 01, 03` line under the status, using file numbers.
- Comments append under a `## Comments` heading at the bottom of the file, newest last.

## When a skill says

- **"Post the parent issue":** write `spec.md` in a fresh feature directory.
- **"Create an issue":** write the next numbered file in `issues/`.
- **"Read the issue":** read the file at the referenced path or number.
- **"Search":** `grep -ril "<term>" .scratch/` reads every spec and issue file, `Status: closed`
  ones included; read each match's `## Comments`.
- **"Comment":** append under `## Comments`.
- **"Close":** set `Status: closed` and append the closing note as a comment.

## Labels

| Role | Status value | Meaning |
|---|---|---|
| Ready for agent | `ready-for-agent` | A slice an agent can build without a person |
| Ready for human | `ready-for-human` | A slice that needs a person (credentials, a manual step) |

Specs, maps, and decisions are told apart by their file names and locations below, so they need no
label. Any other label, such as `review-rule`, goes on a `Labels:` line under the status.

## Records

- **Rulings** (a decision made without stopping: what, why, cost if wrong) are comments in the
  slice's file.
- **Progress** is the checklist of slices in `spec.md` plus the git log. Commits reference the
  slice's file number.

## Forge checks

Issues stay local, but a branch pushed to a forge still runs its CI, and `compost:implement` reads
it after every push. When `git remote -v` points at GitHub or GitLab, copy that forge's **Checks**,
**Failed log**, and rerun commands from [GitHub](issue-tracker-github.md) or
[GitLab](issue-tracker-gitlab.md) here (the branch form; there is no pull request). With no forge
remote, or a forge with no CI, write `- **Checks:** none` and implement skips the reading.

## Map operations

Used by `compost:slice` for map issues.

- **Map:** `.scratch/<effort>/map.md`.
- **Decision:** `.scratch/<effort>/decisions/<NN>-<slug>.md` with a `Kind:` line and a `Status:`
  line of `open`, `claimed`, or `resolved`.
- **Frontier:** decisions that are `open`, or `claimed` with a claim that has expired, and whose
  `Blocked by` files are all `resolved`; lowest number wins.
- **Claim:** set `Status: claimed`, add a `Claimed: <session> <time>` line (time as in Comment tags), and save; wait a
  few seconds, then keep the claim only if compost's `frontier.py claim <file> --tracker local` prints your
  session (two sessions writing one file leave one line, so exactly one of them keeps it). A claim
  whose session has tagged nothing on the decision for a day has expired: take it over by
  rewriting the line.
- **Comment tags:** a comment ends with `compost-session: <id> <time>`, the time from
  `date -u +%Y-%m-%dT%H:%M:%SZ`; it is the only clock a file has, so never guess it. The line
  above it is `compost-version: <version>`, from `frontier.py version`.
- **Resolve:** append the answer under `## Answer`, set `Status: resolved`, then add the gist and
  link to the map's Decisions so far.
