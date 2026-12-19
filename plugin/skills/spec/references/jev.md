# Jev calls in spec

Two narrow judgments in spec (and the ADR offers in deepen and implement) go to Jev first: a
typed model that answers in a second or two for a fraction of a cent. Write the input JSON to a
file with your file tool (not a heredoc or `$(mktemp)`, which permission checks refuse) and run:

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> --input <file>
```

Exit 0 prints the judgment as JSON. Exit 2 means the input is malformed: fix it. Exit 3 means Jev
is unavailable (no key, or the API failed): make the call yourself with the manual procedure in the
step that sent you here. Jev never writes text for the spec; it grades what you hand it, and the
raw probabilities sit beside every decision so you can overrule it out loud.

## question-value (step 4)

Input: the refined prompt so far, and every candidate question for this round with its options.
Mark a question `"frontier": false` when it depends on one still open. `id` defaults to Q1, Q2...

```json
{"request": "Let customers and support staff cancel orders.",
 "questions": [
   {"question": "Should a partially shipped order be cancellable?", "options": ["No: once anything ships, only returns", "Yes, the unshipped lines only"]},
   {"question": "Should the confirmation say 'cancelled' or 'canceled'?", "options": ["cancelled", "canceled"]},
   {"question": "Is a cancellation email sent?", "options": ["Yes", "No"], "frontier": false}]}
```

Output: `round` lists the ids to ask, most valuable first, at most five. Each question carries its
`value` (0 = the answer changes nothing built, 1 = a detail, 2 = which behaviors get built, 3 =
architecture or scope) and a `decision`: `ask`, `assume` (below 1.7: take your recommended answer
and list it as an assumption), `later` (not on the frontier), or `next-round` (valuable, but the
round is full).

## adr-worthy (spec step 5, deepen step 7, implement step 9)

Input: the ruling as you would post it. A string is accepted as `what` alone, but the why, the
alternatives, and the cost if wrong are what the judgment rests on.

```json
{"ruling": {"what": "Track work in GitHub issues, never beads.",
            "why": "Issues are where people look and they link to PRs; beads is a second tracker only Claude reads.",
            "alternatives": "beads; markdown plan files",
            "cost_if_wrong": "Rewriting every skill's tracker steps and migrating open work."}}
```

Output: the three tests as probabilities and `offer_adr`, true only when all three clear their
thresholds (hard to reverse 0.65, surprising 0.5, real trade-off 0.6). Offer the ADR only then.

```json
{"what": "Track work in GitHub issues, never beads.", "hard_to_reverse": 0.91, "surprising": 0.58,
 "trade_off": 0.84, "offer_adr": true}
```

Several at once: `rulings` takes a list, judged concurrently.
