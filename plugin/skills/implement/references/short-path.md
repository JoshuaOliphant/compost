# The short path

How `compost:implement` takes one issue with its own criteria and no sub-issues, or a small change
nobody filed. "The next ticket" is the most urgent open issue that is ready for an agent and not
blocked. Everything happens in this session. Step numbers are implement's own.

1. **Say who is there.** When the user typed the request and didn't say to work without them, the first
   words of your first message after implement loads are this line, as plain text:

   ```text
   Attended short path: the user asked for this and can answer.
   ```

   The Stop hook reads it, and then you may ask them a question ([the stop guard](stop-guard.md)). After
   other words, or in a later message, it counts for nothing until they write again. `frontier.py
   issues` on an issue that turns out to have sub-issues takes it back. Leave it out of a scheduled or headless
   run, and when the ask was to finish while they're away: there you decide, post the ruling, and stop
   only for step 9's list. When they later say to go on without them, or the issue turns out to have
   sub-issues, print `Unattended short path:` the same way, which takes the first line back.
2. **Orient** by step 1, for what this issue has. Only read here: whatever step 1 would set up or write
   waits for the worktree step 3 makes, so the user's checkout stays as it is. Print the Stops block when it or its parent has a Run
   contract. A missing contract, parent or checklist is no gap: write none and ask for none. An
   architectural issue still needs its approval. Tag each comment you post as step 2 says.
3. **Branch** by step 3, always in a worktree of your own, and leave the user's checkout as it is: their
   other edits would be tested along with yours, and their other commits would be pushed. Name the branch
   for the issue or the change, and start it from `origin/<target>`: the integration branch the issue's
   parent names, else the default branch. A change to an open pull request
   starts from `origin/<its branch>`, and each push goes to `HEAD:<its branch>`; the target is then the
   branch it merges into. Record `--base origin/<target>` either way, since your own pushes move the other.
   A repo with no remote has no `origin/<target>`: use `<target>` itself, and push nothing.
   - **The work sits uncommitted in their checkout:** read `git status --porcelain -uall` there and pick
     the files that are part of it. From your worktree run
     `git --literal-pathspecs -C <their checkout> diff --binary HEAD -- <files> | git apply --3way`, with
     each name quoted, and copy the new files over. Check that `git status --porcelain -uall` lists those
     files and no others, and commit, since the build steps undo code to see a test fail.
   - **The work needs commits of theirs that your start lacks** (`git log --oneline <start>..HEAD` in
     their checkout): start from the last commit it needs, not from a branch that has later ones too; a
     change to an open pull request keeps its start and cherry-picks them. First fetch, and check that
     origin has each (`git branch -r --list 'origin/*' --contains <commit>` names a branch). One it hasn't is never published on a ruling.
     Ask; with nobody there, their OK is a missing prerequisite, which is on step 9's list.

   Never take a file that may hold a secret. Name in your reply the files and commits you left out.
4. **Build** by the [build steps](build-steps.md). Commit the version bump step 5 describes when the repo
   wants one. Then load `compost:verify`.
5. **Review** by step 6, its rounds of fixes included, over the whole branch, with the merge-base with the
   target as the base. This stands in for step 10's review. With no issue, pass the user's request, word for
   word, as the spec, and under it each AC-N you gave it in step 1 of the build steps. For a change to an open pull request, the base is that pull request's head
   before you began, and the request is the spec even when the pull request has an issue. Earlier commits
   there that no round has read go first, in a round of their own against that pull request's issue or
   Goal, which doesn't count toward step 6's three.
6. **Finish.** Comment on the issue as step 7 says, and leave the issue open and its parent's checklist
   alone: the pull request closes the issue when it merges, and `compost:finish` ticks it then. Push and
   load `compost:finish`. With no issue, the AC table, the rulings, a red stop record and the review's
   comment go on the pull request it opens, or in your report when none will open (a local tracker).

Steps 8 and 9 hold all the way, and with no issue, what they post on one is kept for the pull request.
Work that turns out to hold more than one issue goes to `compost:slice`.
