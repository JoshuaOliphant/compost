# Issue tracker: GitHub

Specs, slices, and maps for this repo live as GitHub issues. Use `gh api` (GitHub's REST API) for
every operation. Run inside a clone, it fills `{owner}/{repo}` from the clone's remotes. The
porcelain commands (`gh issue view`, `list`, `create`, `comment`, `edit`, `close`; `gh pr create`,
`edit`, `view`, `ready`, `merge`, `close`; `gh repo view`) go through GraphQL, which Claude Code
cloud sessions block with an HTTP 403; REST works there and locally.

## Commands

In a fork, `{owner}/{repo}` can name the upstream parent: `gh api` takes the first remote ranked
`upstream`, then `github`, then `origin`, ignores `gh repo set-default`, and yields only to
`GH_REPO`. Before the first `gh` call of a session or subagent, read or write, compare
`gh api repos/{owner}/{repo} --jq .full_name` with the `owner/name` in `git remote get-url origin`,
ignoring case (a renamed repo answers with its new name and passes too). When they differ, prefix
every `gh` call with `GH_REPO=<that owner/name>` (an `export` dies with its Bash call), so nothing
is read from or filed in someone else's repo. `frontier.py` reads origin's repo by name on its
own, and says so when gh would read another.

- **Create:** `gh api repos/{owner}/{repo}/issues -f title="..." -f "labels[]=..." -F body=@-` with
  a heredoc body on stdin. It prints the new issue's JSON; `--jq .number` keeps just the number.
- **Read:** `gh api repos/{owner}/{repo}/issues/<n> --jq '.title, .state, .body'`, then
  `gh api repos/{owner}/{repo}/issues/<n>/comments --paginate --jq '.[] | .user.login, .body'`.
- **List:** `gh api "repos/{owner}/{repo}/issues?state=open&labels=<label>" --paginate --jq '.[] | select(.pull_request | not) | {number, title, labels: [.labels[].name], assignees: [.assignees[].login]}'`.
  The issues endpoint returns pull requests too; the `select` drops them.
- **Search:** `gh api -X GET search/issues -F q='repo:{owner}/{repo} is:issue <terms>' -F per_page=100 --paginate --jq '.items[] | {number, title, state, state_reason}'`.
  `-F`, not `-f`: gh fills `{owner}/{repo}` only in the path and in `-F` values. With no `state:`
  qualifier it finds closed issues too; `state_reason` tells `completed` from `not_planned`.
  Search returns at most 1,000 results and allows a few calls a minute.
- **Comment:** `gh api repos/{owner}/{repo}/issues/<n>/comments -F body=@-` with a heredoc body.
- **Labels:** `gh api repos/{owner}/{repo}/issues/<n>/labels -f "labels[]=..."` to add,
  `gh api -X DELETE repos/{owner}/{repo}/issues/<n>/labels/<label>` to remove.
- **Close:** comment first, then
  `gh api -X PATCH repos/{owner}/{repo}/issues/<n> -f state=closed -f state_reason=completed`
  (`not_planned` for a won't-do).
- **Sub-issue:** `gh api --method POST repos/{owner}/{repo}/issues/<parent>/sub_issues -F sub_issue_id=<child-db-id>`.
  Where sub-issues aren't enabled, add the child to a task list in the parent body and put
  `Part of #<parent>` at the top of the child.
- **Blocking:** `gh api --method POST repos/{owner}/{repo}/issues/<n>/dependencies/blocked_by -F issue_id=<blocker-db-id>`.
  Always also write a `Blocked by #<n>` line in the body, so the edge is readable everywhere.
- **Database id** (needed by the two calls above, not the `#number`):
  `gh api repos/{owner}/{repo}/issues/<n> --jq .id`.

GitHub numbers issues and pull requests in one sequence, so a bare `#42` may be either:
`gh api repos/{owner}/{repo}/issues/42 --jq '.pull_request != null'` prints `true` for a pull request.

## Pull requests

Used by `compost:finish`, and **Checks** by `compost:implement` after every push. `{owner}/{repo}`
fills in as above; `<n>` is the pull request number.

- **Default branch:** `gh api repos/{owner}/{repo} --jq .default_branch`.
- **Create (draft):** `gh api repos/{owner}/{repo}/pulls -f title="..." -f head=<branch> -f base=<target> -F draft=true -F body=@- --jq '.number, .html_url'`
  with the PR body as a heredoc on stdin.
- **Edit body:** `gh api -X PATCH repos/{owner}/{repo}/pulls/<n> -F body=@-` with a heredoc body.
- **Ready for review:** the forge refuses to merge a draft, and the public REST API has no
  endpoint for leaving draft. Locally, `gh pr ready <n>` (GraphQL). In a Claude Code cloud session
  that is blocked; use `gh api -X POST repos/{owner}/{repo}/pulls/<n>/ccr/ready_for_review`, an
  endpoint specific to cloud sessions that the 403 message names.
- **Merge (merge commit):** `gh api -X PUT repos/{owner}/{repo}/pulls/<n>/merge -f merge_method=merge`.
  Never `squash` or `rebase` unless the user asks.
- **Close without merging:** `gh api -X PATCH repos/{owner}/{repo}/pulls/<n> -f state=closed`.
- **Merge state:** `gh api repos/{owner}/{repo}/pulls/<n> --jq '{mergeable, mergeable_state, sha: .head.sha}'`.
  `mergeable` is `null` while GitHub is still computing it; read it again.
- **Checks:** `gh api --paginate repos/{owner}/{repo}/commits/<sha>/check-runs --jq '.check_runs[] | {id, name, status, conclusion}'`,
  plus `gh api repos/{owner}/{repo}/commits/<sha>/status --jq '.statuses[] | {context, state}'` for CI
  that reports commit statuses. `<sha>` is the pushed head; this works on a branch with no PR.
- **Failed log:** `gh api repos/{owner}/{repo}/actions/jobs/<check run id>/logs` (an Actions check
  run's id is its job id).
- **Rerun failed jobs:** `gh api -X POST repos/{owner}/{repo}/actions/runs/<run id>/rerun-failed-jobs`,
  the run id from `gh api repos/{owner}/{repo}/actions/jobs/<check run id> --jq .run_id`.
- **Review threads:** `gh api --paginate repos/{owner}/{repo}/pulls/<n>/comments --jq '.[] | {id, in_reply_to_id, user: .user.login, path, line, body}'`
  and `gh api --paginate repos/{owner}/{repo}/pulls/<n>/reviews --jq '.[] | {user: .user.login, state, body}'`,
  plus the PR's conversation, `gh api --paginate repos/{owner}/{repo}/issues/<n>/comments --jq '.[] | {user: .user.login, created_at, body}'`.
  REST can't see whether a thread is resolved, so a thread is open until it has a reply that
  settles it.
- **Reply to a thread:** `gh api repos/{owner}/{repo}/pulls/<n>/comments/<id>/replies -f body=...`.

## Labels

| Role | Label in this repo | Meaning |
|---|---|---|
| Spec | `spec` | The parent issue holding a spec from `compost:spec` |
| Ready for agent | `ready-for-agent` | A slice an agent can build without a person |
| Ready for human | `ready-for-human` | A slice that needs a person (credentials, a manual step) |
| Map | `map` | A map issue for long, foggy work |
| Decision | `decision` | A decision sub-issue of a map |
| Batch | `batch` | The parent of one `compost:sift` pass's small findings |

Edit the middle column if the repo already uses other names for these roles. `compost:setup`
creates every label in the middle column that the repo lacks with
`gh api repos/{owner}/{repo}/labels -f name=<name>`.

## Records

- **Rulings** (a decision made without stopping: what, why, cost if wrong) are comments on the
  issue being worked, summarized in the pull request.
- **Progress** is the checklist of slices on the parent issue plus the git log. Commits reference
  the issue number; the issue closes when its pull request merges.

## Map operations

Used by `compost:slice` for map issues.

- **Map:** one issue labelled `map`; its decisions are sub-issues labelled `decision`.
- **Frontier:** the map's open sub-issues with no open blocker
  (`issue_dependencies_summary.blocked_by` is 0, or every issue on the `Blocked by` line is
  closed) and no live claim (see `compost:slice`'s map reference); first in map order wins.
- **Claim:** post a comment `Claimed by <session>` (`gh api repos/{owner}/{repo}/issues/<n>/comments -f body=...`),
  then keep the claim only if compost's `frontier.py claim <n> --tracker github` prints your session (the
  earliest claim whose session is live). Every session runs as the same user, so an assignee
  can't tell two of them apart.
- **Resolve:** comment the answer and close the issue (Commands above), then add the gist and link
  to the map's Decisions so far.
