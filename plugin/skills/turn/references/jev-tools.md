# Jev tools for turn

Two typed judgments that `turn` calls through
`uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> key=value ...`; the output is JSON on stdout.
Pass the input as arguments, not a file: `key=value` sets a string, `key:=value` a number or
boolean (`start:=40`), and a repeated key builds a list. Quote values that hold spaces. Keep the
command free of `$(...)`, `>` redirects, heredocs and braces: Claude Code's permission checks refuse
those outside bypass mode, and a refused call quietly becomes the manual fallback. Code gathers the descriptions and passages and
applies the thresholds; Jev only picks or checks. Every answer carries its raw probabilities, so you
can overrule a decision you disagree with.

Exit codes: 0 answered, 2 bad input (the message says what is missing), 3 Jev unavailable (no
`typesafe_api_key` option set, or the API failed; `TYPESAFE_BASE_URL` and
`TYPESAFE_DEFAULT_MODEL` point the tools at a local Ollaya server instead, as compost's README
says; there, a model whose option budget is smaller than a tool's list refuses that ask with exit
3, and a server left behind a system proxy needs `NO_PROXY=localhost,127.0.0.1`). On 2 or 3, make
the call yourself as the calling step describes. Answers are cached by content, so a re-run over
unchanged input costs nothing.

## route

Which compost skill each prompt should load, or `none`, from the skills' descriptions alone: the
same choice Claude makes when it picks a skill. `margin` is the gap between the top two skills;
`close` marks a margin under 0.15, where a description edit could tip the choice. The regression set
is `$COMPOST_EVALS/route.json` in the private compost-evals checkout (30 real prompts with the
skills acceptable for each); it routed 27 of 30 to an acceptable skill and all 4 unrelated prompts
to `none`. Without a checkout the eval skips, and nothing has measured the routing.

Input: `prompt` or `prompts`. Output per prompt: `skill`, `margin`, `close`, `probabilities`.

## rulings-lint

Passages of compost's own markdown that drift from its rulings: an unallowed stop for the user,
asking permission to spawn agents, a test-first ritual, a time or context size rule, a tracker
other than the issue tracker, and new tests where existing ones should be extended. Each passage gets
one probability per rule; a rule flags at 0.5, except an unallowed stop at 0.45 and a test-first
ritual at 0.7. Passages from `spec`, `setup`, `finish`, and slice's map interview carry
a note that the user takes part there, so asking them is not held against the text.

Measured on 36 real passages (24 from compost that an earlier version flagged wrongly, 12 known
violations from superpowers, pstack, Matt Pocock's skills, autonomous-sdlc, and impeccable): 10 of
13 violations caught with 2 to 4 false flags across three runs, where the first version caught 2 of
4 at a third precision. Unallowed stops are the weak rule, with scores for real and false stops
both near 0.45; a clear approval gate scores above 0.6. Over the whole plugin (1,000 passages,
about 1M input tokens) it raised 3 flags. These figures count 2 violations of a redaction rule since
retired, and nothing has been measured without it. It is a triage aid: read each flag and rule on it.

Input: `{}` lints `skills/`, `canon/`, `agents/`, and `README.md`; `paths` limits it to some files.

```json
{"tool": "rulings-lint", "passages": 1000, "flagged": 1, "flags": {
  "unallowed_stop": [{"file": "skills/slice/references/map-issue.md", "line": 80, "heading": "Charting the map",
    "excerpt": "1. Settle the destination with the user first, in an interview round; it fixes the scope.",
    "probability": 0.459}],
  "asks_to_spawn": [], "tdd_ritual": [], "size_rule": [], "other_tracker": [],
  "new_test_bias": []}}
```
