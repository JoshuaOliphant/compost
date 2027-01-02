# The short path

How `compost:implement` takes one issue with its own criteria and no sub-issues, or a small change
nobody filed. "The next ticket" is the most urgent open issue that is ready for an agent and not
blocked. Everything happens in this session. Step numbers are implement's own.

1. **Say who is there.** When the user typed the request and didn't say to work without them, print
   this line in your first message after implement loads, before anything else you write, as plain text at
   the start of a line:

   ```text
   Attended short path: the user asked for this and can answer.
   ```

   The Stop hook reads it, and then you may ask them a question ([the stop guard](stop-guard.md)). In a
   later message it counts for nothing, until they write again. Leave
   it out of a scheduled or headless run, and when the ask was to finish while they're away: there you
   decide, post the ruling, and stop only for step 9's list. When they later say to go on without them,
   print `Unattended short path:` the same way, which takes the first line back.
2. **Orient** by step 1, for what this issue has. Print the Stops block when it or its parent has a Run
   contract. A missing contract, parent or checklist is no gap: write none and ask for none. An
   architectural issue still needs its approval. Tag each comment you post as step 2 says.
3. **Branch** by step 3, named for the issue or the change. A change to an open pull request goes on
   that pull request's branch. When the work asked about sits uncommitted in the user's checkout, copy it
   and leave their checkout as it is: read `git status --porcelain -uall` there, pick the files that are
   part of the work, and from the new worktree run
   `git -C <their checkout> diff --binary HEAD -- <files> | git apply --3way`, then copy the new files over.
   Commit that first, since the build steps undo code to see a test fail. Name in your reply the files you
   left out, and never take one that may hold a secret. When the patch conflicts because it
   rests on commits origin doesn't have, publishing those is the user's call: ask, or with nobody there
   stop and say so.
4. **Build** by the [build steps](build-steps.md). Commit the version bump step 5 describes when the repo
   wants one. Then load `compost:verify`.
5. **Review** by step 6, its rounds of fixes included, over the whole branch, with the merge-base with the
   default branch as the base. This stands in for step 10's review. With no issue, pass the user's request,
   word for word, as the spec. For a change to an open pull request, the base is that pull request's head
   before you began, and the request is the spec even when the pull request has an issue. Earlier commits there that no
   round has read go first, in a round of their own against that pull request's issue or Goal, which
   doesn't count toward step 6's three.
6. **Finish.** Comment on the issue as step 7 says, and leave the issue open and its parent's checklist
   alone: the pull request closes the issue when it merges, and `compost:finish` ticks it then. Push and
   load `compost:finish`. With no issue, the AC table, the rulings, a red stop record and the review's
   comment go on the pull request it opens.

Steps 8 and 9 hold all the way, and with no issue, what they post on one is kept for the pull request. Work that turns out to hold more than one issue goes to `compost:slice`.
