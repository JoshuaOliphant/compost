# Checks after each push

Local green proves the feature branch, not what the forge's CI makes of it. `compost:implement`
step 5 pushes after every landing; read the head's checks after each push and settle a red one
before the next lane starts, so a red pipeline never sits unseen until `compost:finish`.

1. **Find the command.** Use the tracker doc's **Checks** command (and **Failed log** and the rerun
   command beside it). A tracker doc that has none takes them from `compost:setup`'s tracker
   reference for its forge (GitHub or GitLab, whichever `git remote -v` points at); add them to
   the doc on the feature branch. `Checks: none` (a repo with no forge CI) skips this reading.
2. **Let running checks finish.** A check that is queued or in progress is not green. Read again
   until every check on the pushed head has a conclusion; start no lane on a pending head. The
   `compost/ready` status is no such check: it waits for verify and review of the whole branch, so
   with only that one pending or failing, CI is finished. Never wait for it, rerun it or diagnose it;
   `compost:finish` step 1 settles it at the end. A
   check that never finishes is an infrastructure failure (below).
3. **Classify a red check** by `compost:finish` step 5's **CI** bullet, mapped onto a run:
   - **Flake or infrastructure** (a timeout, a lost runner, a failed download): one fresh run of
     the failed jobs with the rerun command; the same failure twice was never a flake.
   - **Stale base** (a failure in code the diff never touched, and `git merge-base
     --is-ancestor origin/<default> HEAD` exits 1): don't go to finish's step 4. Merge the moved
     `origin/<default>` into the feature branch as step 3 does for a resumed run, run the suite,
     push, and read the checks again.
   - **Broken target** (the same failure on the default branch's own latest CI): file an issue
     for it, post a ruling on the parent, and commit nothing for it here.
   - **Caused by the diff:** handle it like a red suite after a merge. It goes to
     `compost:diagnose` on the feature branch (a fix seen failing before it passes, then
     `compost:verify`), lands as its own commit, is pushed, and the checks are read again. Review
     has not passed this code yet (step 6 reviews it next), so it is no review miss; the issue's
     review sees the fix.
4. **Record it.** A red check and what settled it is a comment on the issue that landed, in the
   ruling format when it took a judgment (a rerun, a broken target).
