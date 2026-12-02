# Eval case capture

After a merge this skill made, record the merged change as a `captured` case in the project's eval
store, so the project's own eval set grows with no one remembering to do it
(`skills/setup/references/eval-cases.md` says what a case is and how it is used).

1. **Name the landed commit.** With a pull request, read the commit it landed as, which the
   tracker doc's **Merge state** command does not return: on GitHub
   `gh api repos/{owner}/{repo}/pulls/<n> --jq '{merge_commit_sha, commits}'`, on GitLab
   `glab mr view <n> -F json --jq '{merge_commit_sha, squash_commit_sha}'` (the squash commit when
   set). Then `git fetch origin` so it is local. Without a pull request, it is the merge commit
   you built. The start defaults to its first parent, right for a merge or squash commit; for a
   rebase merge of k commits pass `--start <sha>~<k>` in step 3.
2. **Freeze the request.** Fetch the issue's body now, without its comments, through the tracker
   in `docs/agents/issue-tracker.md`: the issue the pull request closes, or the parent for a PR
   that closes a parent and its sub-issues. Write it to a temp file. With no issue, use the pull
   request's description and add `--source pr-description`.
3. **Capture:**

   ```bash
   uv run ${CLAUDE_PLUGIN_ROOT}/scripts/evalcases.py capture --fix <sha> --request-file <file> \
     --issue <id> --pr <n> --branch "$branch"
   ```

   The first capture records the store's default location for the project if none is recorded.
4. **Report, never block.** Put the result in finish's report:
   - exit 0: the case id and where it was stored;
   - exit 3: no case was captured because the change added or changed no tests;
   - exit 2, a missing `uv`, or any other failure: capture failed, with its printed reason.

   The merge stands either way. Don't retry a failed capture or ask about it; the user can rerun
   the command later.
