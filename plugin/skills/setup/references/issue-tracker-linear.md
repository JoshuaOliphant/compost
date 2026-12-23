# Issue tracker: Linear

Specs, slices, and maps for this repo live as Linear issues. Use the Linear connector's tools
(`mcp__Linear__*`); there is no CLI. Pull requests stay on the repo's forge: take the **Pull
requests** commands from [GitHub](issue-tracker-github.md) or [GitLab](issue-tracker-gitlab.md)
(whichever `git remote -v` points at) and copy that section, **Checks** included, into
`docs/agents/issue-tracker.md`; `compost:implement` reads the checks after every push.

Record the workspace, the team key, and (if the repo has one) the project here, and pass `team`
(and `project`) on every create. Identifiers look like `<KEY>-17`; the examples use `OLI`.

## Commands

- **Create:** `save_issue` with `team`, `project`, `title`, `description` (Markdown, real newlines),
  `labels`. It returns the identifier.
- **Read:** `get_issue` (`id: "OLI-17"`), then `list_comments` (`issueId`); `get_issue` does not
  return comments.
- **List:** `list_issues` with `team`, `project`, and `label`, `state`, `parentId`, `query` as
  needed. Follow `cursor` while `hasNextPage` is true.
- **Search:** `list_issues` with `team`, `project`, `query: "<terms>"` and `includeArchived: true`,
  and no `state`, so Done, Canceled and Duplicate issues come back too. Follow `cursor` while
  `hasNextPage` is true.
- **Comment:** `save_comment` with `issueId` and `body`.
- **Labels:** `save_issue` with `id` and `addLabels` / `removeLabels`. Never pass `labels` on an
  update: it replaces the whole set. Create a missing label with `save_issue_label`.
- **Close:** comment first, then `save_issue` with `id` and `state: "Done"` (`"Canceled"` for a
  won't-do). Check the team's states with `list_issue_statuses`; the default set is Backlog, Todo,
  In Progress, In Review, Done, Canceled, Duplicate. Opening a pull request is not done: move the
  issue to `In Review` then, and to `Done` when the pull request merges.
- **Sub-issue:** `save_issue` with `parentId: "OLI-<parent>"` on create, or on an existing issue.
- **Blocking:** `save_issue` with `blockedBy: ["OLI-<n>"]`. Also write a `Blocked by OLI-<n>`
  line in the body, so the edge is readable everywhere.
- **Branch name:** use the issue's `gitBranchName` from `get_issue`; it contains the identifier,
  which links the branch and its pull request to the issue.

A bare `#42` in an issue body links to a GitHub pull request or issue in whichever repo Linear
guesses. Write `OLI-<n>` for Linear issues and a full URL for GitHub ones.

## Labels

| Role | Label | Meaning |
|---|---|---|
| Spec | `spec` | The parent issue holding a spec from `compost:spec` |
| Ready for agent | `ready-for-agent` | A slice an agent can build without a person |
| Ready for human | `ready-for-human` | A slice that needs a person (credentials, a manual step) |
| Map | `map` | A map issue for long, foggy work |
| Decision | `decision` | A decision sub-issue of a map |
| Batch | `batch` | The parent of one `compost:sift` pass's small findings |

Linear's own `Bug`, `Feature` and `Improvement` labels are the user's to triage; compost never
reads them.

## Records

- **Rulings** (a decision made without stopping: what, why, cost if wrong) are comments on the
  issue being worked, summarized in the pull request.
- **Progress** is the sub-issues of the parent plus the git log. Commits and pull request bodies
  name the issue (`OLI-<n>`); the issue reaches `Done` when its pull request merges.

## The Linear snapshot

`frontier.py` and `sift.py` cannot call the connector, so the session writes what the connector
returned to one JSON file in the scratchpad, `{"issues": [...], "blockers": [...]}`, and passes it
as `--snapshot <file>`. Both scripts read the same shape. Each command's section below lists the
fields it needs.

- `issues[]`: `identifier`, `state`, `stateType` (optional), `labels`, `title`, `createdAt`,
  `parent`, `children`, `blockedBy`, `description` (optional), and `comments` (optional,
  `[{"body", "createdAt"}]`). `parent` is the parent's identifier or `null`. `children` and
  `blockedBy` are identifiers.
- `blockers[]`: `identifier`, `state` and `stateType` (optional), for each named blocker that
  `issues` lacks, such as a closed one or one in another project. A blocker here counts by its
  state alone and gets no row.

Give `stateType` when the connector does (`backlog`, `unstarted`, `started`, `completed`,
`canceled`). `completed` and `canceled` count as closed, whatever the state is named. Without
`stateType`, a state named Done, Canceled, Cancelled or Duplicate is closed. A blocker that the
snapshot does not hold in a closed state still blocks. A `description` names blockers too, outside
fenced code: a `Blocked by OLI-n` line (or Linear's own mention of OLI-n), a `Blocked by #n` line for
that team's issue n, or the bullets under a `## Blocked by` section. A snapshot is a moment in time: write it fresh before each
run.

## Reading states with `frontier.py`

Read the parent and every sub-issue with the connector: `list_issues` with `parentId`, `get_issue`
with `includeRelations: true` for `blockedBy`, and `list_comments` for each. Fill `identifier`,
`state`, `stateType`, `labels`, `description`, `children`, `blockedBy` and `comments`:

```json
{"issues": [
  {"identifier": "OLI-10", "state": "In Progress", "stateType": "started", "labels": ["spec"],
   "description": "...", "children": ["OLI-11", "OLI-12"], "blockedBy": [], "comments": []},
  {"identifier": "OLI-12", "state": "Todo", "stateType": "unstarted", "labels": ["ready-for-agent"],
   "description": "...", "children": [], "blockedBy": ["OLI-11", "OLI-120"],
   "comments": [{"body": "Started oli-12-slug\n\ncompost-version: 0.87.0\ncompost-session: s-1a2b", "createdAt": "2026-11-21T06:00:00Z"}]}
 ],
 "blockers": [
  {"identifier": "OLI-120", "state": "Done", "stateType": "completed"}
]}
```

Keep the parent's `description` as the connector returns it, since a sub-issue ticked on its
checklist counts as done. Put each blocker that is not itself a sub-issue in `blockers`, so a Done
one counts as done. Then run `frontier.py issues OLI-10 --tracker linear --snapshot <file>`. A
branch named `oli-12-slug` or `user/oli-12-slug` (Linear's `gitBranchName`) counts as issue 12's
branch.

## Reading the backlog with `sift.py`

`compost:sift` lists what a pass could take with `sift.py`. List the project's open issues
(`list_issues` with `team` and `project`, following `cursor`), read each Backlog one's relations
(`get_issue` with `includeRelations: true`), and fill `identifier`, `title`, `description`, `state`,
`stateType`, `labels`, `createdAt`, `parent`, `children` and `blockedBy`:

```json
{"issues": [
  {"identifier": "OLI-431", "title": "The stop guard logs a stop it allowed twice",
   "state": "Backlog", "stateType": "backlog", "labels": ["repo:compost"],
   "createdAt": "2026-11-30T17:12:00Z", "parent": null, "children": [], "blockedBy": ["OLI-120"]}
 ],
 "blockers": [
  {"identifier": "OLI-120", "state": "Done", "stateType": "completed"}
]}
```

`issues` holds every open issue of the project, and each gets a row; `createdAt` puts the
candidates in order, so an issue without it stops the listing. An issue that another one names
as its `parent` counts as having sub-issues, whatever its own `children` say. Then run
`sift.py candidates --tracker linear --snapshot <file>`.

## Map operations

Used by `compost:slice` for map issues.

- **Map:** one issue labelled `map`; its decisions are sub-issues labelled `decision`.
- **Frontier:** the map's open sub-issues (state not Done, Canceled, or Duplicate) with no open
  blocker (every `blockedBy` issue is Done) and no live claim; first in map order wins.
- **Claim:** post a comment `Claimed by <session>`, then snapshot the decision (as above, with its
  comments) and keep the claim only if `frontier.py claim OLI-<n> --tracker linear --snapshot <file>`
  prints your session (the earliest claim whose session is live).
- **Resolve:** comment the answer and close the issue (Commands above), then add the gist and link
  to the map's Decisions so far.
