---
name: review
description: Reviews a verified change with subagents on two axes, Standards and Spec, then works through the findings that survive. Run it after compost:verify passes on every issue, without being asked. Use when someone says "review this branch", "review my changes", "check this against the issue", "does the approach fit", or "I want to sign off on the diff myself".
license: MIT
---

# Review

A change that passes its tests can still break the repo's rules or quietly miss what the issue asked for. Review catches both before the change reaches `compost:finish`. Subagents do the reviewing so the reviewer never shares the author's context, and each finding has to survive a skeptic before it costs you a fix.

Run this after `compost:verify` passes on every issue. Nobody needs to ask.

## Steps

1. **Run the review workflow.** Run `/compost:review-changes` with `{base, head, issue, dir}`, `dir` being `git rev-parse --show-toplevel` in the checkout under review, since its agents may start in another. Leave `base` out to review against the merge-base with the default branch. Leave `head` out to review up to `HEAD`; pass it to review one issue's commits on a branch that has moved on, such as `<merge>^2` for an issue landed by a merge. Pass `issue` when you know the issue, as the tracker writes its id (`42`, `bd-a1b2.3`, `group/project#12`, `OLI-66`), since the Spec axis needs its AC-N. When the tracker is read through tools (an MCP tracker such as Linear), fetch the issue and comments yourself and pass the text, headings and all, as `spec`. With no issue, pass the user's request word for word as `spec`. The workflow's scope agent rates each changed file's structural risk, so reviewers read the riskiest first, and runs a Standards and a Spec reviewer as `compost:reviewer` subagents in parallel (one on both for a small diff, below); each picks its canon essays and anchors its findings with Jev ([Jev tools](references/jev-tools.md)) and grades their severity itself. Each blocker and major goes to a skeptic told to refute it; minors come back unverified. Pass `skeptics: 3` where a false finding would be expensive; a finding then survives only when most votes cast uphold it (a tie refutes).

   On a later round, pass `since` as the latest `Review round` comment's `Head:` line and `prior` as its `Findings and rulings` list, verbatim. Reviewers then judge only what changed since that head, and a ruled finding stays ruled unless its code changed. With no `Head:` line (an older comment), or a `since` that no longer resolves or is not an ancestor (a rebase; `delta.problem` says so), the whole branch is reviewed; say so in step 6.

   Every change gets this review; its size picks only the path. A diff of 50 changed lines or fewer (insertions plus deletions from `git diff --shortstat`) that scope rates and finds not structural gets one `compost:reviewer` on both axes, its findings split by axis (`path` says `light`). Without a rating for every file, or with `full: true`, it gets two.

   Every reviewer, on either path, returns `checked` beside its findings: what it read, each at a `file:line`, and on Spec one entry per AC-N with its verdict. The workflow fails an axis whose reviewer cites no `file:line` or, on Spec, leaves some AC-N of the spec out of both a cited entry and a finding's claim (evidence does not count), because an empty findings list with nothing behind it is a reviewer that did not look, not a clean diff. That counts every `AC-N` in the spec text, including another issue's it quotes ("keeps #12's AC-3 working"); it errs toward incomplete on purpose, so map it on the re-run below or say in the comment why it doesn't apply. A failed axis still returns its findings, skeptic verdicts and all; take them through step 3, and keep them when the re-run misses them.

   Running the workflow from this skill is the opt-in it needs: it spawns a handful of agents, not dozens. If the Workflow tool is unavailable (as inside a subagent) or the system denies its call (auto mode can refuse it), run the same review by hand per [review by hand](references/by-hand.md): reviewers, skeptic pass and the harness code review below, all of it. Say in the step 6 comment that it ran by hand and why. A denied call is not a skipped review, and the fallback is this procedure, not a retry. If the user themselves declined the call, stop and ask them.

   If the workflow reports an empty diff or an unresolvable base, fix that first: commit the work, or pass the right base. If it skipped the Spec axis because no spec was found, say so in the issue comment in step 6. A change reviewed on one axis has been half reviewed.

   If `complete` is false or an axis's status starts with `failed:`, the review did not happen; `problem` says why. Fix what it names (an unfetchable issue, a reviewer that did not return) and run the workflow again, or the by-hand fallback for that axis with its prompt naming what the last reviewer left out. If the axis is still incomplete, the step 6 comment and any PR note say so and on which axis, never that it found nothing. Never move on to `compost:finish` from an incomplete review.

   A spec can span several repositories: an AC-N it places in another repo comes back under `spec.elsewhere`, is not met by this review, and is handled per [elsewhere criteria](references/elsewhere.md).

   Each axis also returns `preExisting`: real bugs at lines the diff did not change (one graded `pre-existing` at a changed line is judged as a major instead). They never block: don't verify or fix them here, which would widen the change; step 6 records them. The result's `guide` names the review guide (the base's `REVIEW.md` or the defaults): findings in files it skips are dropped, and minors past its cap are cut. Its `## Checks` come back in `checks`, each `triggered` or `not triggered` with why; Standards fails when its `checked` cites no `file:line` for a triggered one.

   Each axis also returns `unjudged`: findings whose skeptics all failed, so nobody tried to refute them. Treat each as a survivor below.

   **Run the harness's built-in code review too, when the diff changes executable code.** Executable means source in a programming language: scripts, hooks, workflows, tests. A diff of only Markdown, prose, or data has nothing for it to hunt; skip it and say why in step 6. Otherwise, while the reviewers run, invoke the code review skill that ships with the harness you are running in: `code-review` in Claude Code (not a plugin's skill of a similar name), `/review` in Codex. It hunts correctness bugs, which neither axis is built to find: on 24 planted bugs it alone caught 7 that the axes' survivors missed, for about $0.40 and 7 findings a diff, so check each one in step 3. Point it at the same range (in Claude Code, the branch as its target, or nothing for the working diff), without `--fix` or `--comment`: its findings go through step 3 like the others, and nothing is posted unchecked. When the harness ships no such skill, or it fails, note that in the issue comment in step 6 and carry on; the two axes are still the review that gates `compost:finish`.

2. **Keep the two axes apart.** Read the Standards and Spec survivors side by side. Don't merge them into one ranked list: code can follow every standard and still build the wrong thing. Keep the built-in review's findings as a third list for the same reason; it has run its own verification, so treat each as a survivor. Skim the refuted lists too. When a skeptic refuted a blocker with reasoning you can see is wrong, check the code yourself and treat the finding as a survivor if it holds.

3. **Verify each survivor against the code before you act on it.** A survivor is a claim, not an order. For each one:
   - Restate what it asks for in one line, in the domain's terms.
   - Open the file at the cited line and check the claim against the code, the tests, and the callers. A skeptic's `correction` replaces the reviewer's citation.
   - If it asks for something to be "done properly" (configurable, generalised, more layers), grep for a caller that needs it first. No caller means you push back: the extra code is speculative generality, the thing [subtract before you add](../../canon/subtract-before-you-add.md) warns against.
   - If it contradicts a ruling already logged on the issue, or an ADR, the ruling stands until someone supersedes it. Push back and cite the ruling.

   Push back with evidence, not tone: the file:line that shows the reviewer wrong, the covering test, the missing caller. When a finding is right, fix it and say what changed. Skip "good catch" and "you're right"; the fix shows you heard it. When you pushed back and then find you were wrong, say so in one line and fix it.

4. **Fix the survivors that hold, one at a time.** Blockers first, then the quick fixes, then anything that reshapes code. Fix at the root ([fix root causes](../../canon/fix-root-causes.md)), and when a fix replaces an interface, replace it: the old code goes in the same change, with no shim left behind. After each fix that changes behaviour, run the tests that cover it. When a Standards survivor is mechanical (a banned API, an import shape, a file in the wrong place), fix the instance and also file an issue for a lint rule, hook, or CI check that would have caught it ([make mistakes impossible](../../canon/make-mistakes-impossible.md)). A judgement survivor a diff can show gets a proposed `REVIEW.md` check ([shape](../setup/references/review-md.md)) citing this issue as Source; the user adds it (unattended: a ruling).

5. **Re-verify.** Once the fixes are in, run `compost:verify` again in full: suite, gates, the AC-N map. If the fixes changed behaviour or touched files the first review didn't see, run the review again the way step 1 ran it, with this round's `since` and `prior` and the built-in review when the diff changes executable code. A finding you pushed back on that comes back from a fresh reviewer deserves a second look, not a second refusal by reflex.

6. **Record the outcome on the issue.** Post one comment, headed `Review round <n>` (one more than the issue's earlier review comments; `compost:implement` counts these for its three-round cap). The next round reads back two parts, so keep their shape: a `Head: <sha>` line, the head the last workflow run of this round reviewed (its result's `head`), and a `Findings and rulings` list, one line per finding: severity (with `reviewerSeverity`, `unsure` or `movedFrom` when set), file:line, claim, and the ruling (fixed in <commit>, pushed back: <reason>, or pre-existing). Around them, write what each axis and the built-in review found, with what each axis checked (for a clean Spec axis, each AC-N and its verdict), the evidence behind each pushback, whether the Spec axis and the built-in review ran, each elsewhere criterion with the repo whose review covers it, the `guide` used and how many minors its cap cut, each triggered check's answer, and whether the review ran by hand and why. That comment is the ruling log `compost:finish` summarises into the PR.

   Then record the round for the pull request's proof block, on the commit it ended on, fixes included:

   ```bash
   uv run ${CLAUDE_PLUGIN_ROOT}/scripts/review_record.py write --json '{"base": "<sha>", "head": "<sha>",
     "round": 1, "path": "workflow", "axes": {"Standards": "completed", "Spec": "completed"}, "built_in": "ran",
     "findings": [{"id": "1-S1", "severity": "major", "outcome": "fixed", "commits": ["<sha>"]}],
     "comment": "<link to the comment>"}'
   ```

   The round read what `head` has and `base` lacks. `head` is the comment's `Head:` line. `base` is the merge-base for a whole branch, the issue's own base for one issue (`<merge>^1` when a merge landed it), or a later round's `since`. Rounds add up, so a pull request is reviewed once they have read all of it between them. An axis is `completed` or `failed: <why>`; only Spec may be skipped, as `skipped: no spec found`. List every finding of this round. To change an outcome later, a fix made after this step included, record that round again: the same base, head, round and comment, with only that finding. When an amend or a rebase took that round's commits off the branch, add `--rewritten`. That settles the finding, not the review: the rewritten commits still need a round, and so does a fix made on top of them. The outcome is `fixed` with its commits, `refuted` (pushed back with evidence), `parked` (real, and a ruling leaves it) or `open`. Leave pre-existing findings out. A blocker or major that is parked or open keeps the pull request from being ready. Work with no issue gets the comment and this record too, the comment on its pull request. When none is open yet, don't open one for it: give the comment in your reply and record `"comment": "in session"`. `compost:finish` posts it on the pull request it opens.

   When the guide was the defaults and no earlier review comment on this issue has a `REVIEW.md offered` line, offer once to write one from [the starter](../setup/references/review-md.md), seeded as it says, and add that line. Unattended, put the proposed text under that line instead of writing the file.

## When the branch is structurally risky

Standards and Spec judge the change against a reference; neither asks whether the approach was the right one. For a branch that adds a module boundary, a new data flow, a new external dependency, shared or global state, or a change that crosses bounded contexts, have a separate agent judge approach fit. This is opt-in: most issues don't need it.

The trigger is the workflow's `risk.structural`: run approach fit when it is true, and keep the flagged file names out of the problem statement, since they hint at the mechanism. When `risk.ranked` is false (`risk.problem` says why), decide from the list above by reading the changed files. The flag misses about one structural file in seven, so a branch you can see adds one of those things still gets the judge.

Follow [approach fit](references/approach-fit.md): a problem statement that describes only the problem, never the mechanism, and one judge subagent with its prompt. Treat its verdict like a survivor from step 3: verify it, and if it names a better approach you agree with, hand the design question to `compost:deepen`.

## When the user wants to sign off themselves

Some changes the user wants to read with their own eyes. When they say so, follow [review-diff](references/review-diff.md). It opens the diff in a local browser for inline comments. Their comments are the user's own review: understand each, ask about anything unclear before changing code, then fix, re-verify, and record them on the issue as in steps 4 to 6.

## Next moves

- `compost:finish` when the review came back complete, no survivors or unjudged findings remain, and verify passes.
- `compost:diagnose` when a finding exposes a defect whose cause you can't see from the cited line.
- `compost:deepen` when approach fit, or a cluster of Standards findings in one module, says the design is the problem.
- The [build steps](../implement/references/build-steps.md) when a Spec finding shows an AC-N that was never built.
