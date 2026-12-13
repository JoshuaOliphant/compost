# Arms, judges, and adherence

Checks that keep an arm's number about the arm. Settle each in the preregistration (step 4) and
apply it in the run (step 7).

## Before the run

- **Pilot the baseline once.** One run of the control on a few cases shows whether the
  instrument has room: a control that already scores at the top (ceiling) or the bottom (floor)
  leaves nothing for the treatment to move. Fix the cases or the instrument before registering;
  the pilot is not a result.
- **Ablate a multi-part change.** When the variant changes several things at once (three new
  rules in one skill), a win credits all of them, dead clauses included. Add a leave-one-out arm
  per part, or a minimal-subset arm, when cutting a part is a decision you would take; say in
  `arms` which parts each arm carries.
- **Fix the judge rule.** A judge model is part of the instrument. Score deterministically where
  a check can decide (a test passes, a file exists, an AC holds) and use the judge only for what
  no check can read. For a pairwise judge, run both orders (A then B, B then A) and count a
  verdict that flips with the order as a tie, which cancels position bias. Record each output's
  length beside the verdict and check whether the winners are just the longer ones (verbosity
  bias). The judge sees sanitized labels, never the arm or model names, and comes from another
  model family than the arms where one is available.

## During and after the run

- **Check adherence from the transcripts, not the summary.** In each treatment run, confirm the
  variant was actually used: the skill loaded (a `Skill` tool call naming it), the changed file
  was read, the hook fired. A run where it never loaded measured the control. compost:spec once
  fired in 0 of 3 Sonnet runs, so this check decides whether a run counts as treatment at all.
- **Check for contamination.** Confirm no run read a sibling arm's checkout, another run's
  output, or git history that holds the answer (a later commit, the fix branch).
- **Report over every assigned run first.** The verdict counts every run the registration
  assigned (intention to treat), with runs that failed adherence or were contaminated scored as
  they came out. List those runs under Deviations; a per-protocol slice that drops them goes under
  Exploratory, never in place of the verdict.
