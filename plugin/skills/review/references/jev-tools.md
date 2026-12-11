# Jev tools for review

Two typed judgments that review, the `compost:reviewer` agent, and spec call through
`uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> key=value ...`; the output is JSON on stdout.
Pass the input as arguments, not a file: `key=value` sets a string, `key:=value` a number or
boolean (`start:=40`), and a repeated key builds a list. Quote values that hold spaces. Keep the
command free of `$(...)`, `>` redirects, heredocs and braces: Claude Code's permission checks refuse
those outside bypass mode, and a refused call quietly becomes the manual fallback. Code lists the candidates and applies the thresholds;
Jev only picks or checks. Every answer carries its raw probabilities or scores, so you can overrule
a decision you disagree with.

Exit codes: 0 answered, 2 bad input (the message says what is missing), 3 Jev unavailable (no
`TYPESAFE_API_KEY` and no Keychain item `typesafe`, or the API failed; `TYPESAFE_BASE_URL` and
`TYPESAFE_DEFAULT_MODEL` point the tools at a local Ollaya server instead, as compost's README
says; there, a model whose option budget is smaller than a tool's list refuses that ask with exit
3, and a server left behind a system proxy needs `NO_PROXY=localhost,127.0.0.1`). On 2 or 3, make
the call yourself as the calling step describes. Answers are cached by content, so a re-run over
unchanged input costs nothing.

## canon-pick

Which canon essays a reviewer of this change should read. One Choice over every essay (its title
and opening paragraph) plus `none` asks whose warning is most at stake; the essays at 0.15 or more
come back, at most three, most at stake first. `probabilities` has every option. A Choice beat
scoring each essay on its own: on 22 labeled changes it reached precision 0.59 to 0.62 and recall
0.59 to 0.65 across three runs, against 0.52 and 0.62 for per-essay scores, at half the tokens, because generic essays like prove-it-works scored
"relevant" on nearly every change. It is a reading list, not a verdict: about two picks in five
are ones a careful reviewer would skip.

Input: `base` and `head` to summarize the range (`jev.py canon-pick base=<sha> head=<sha>`), or
`summary` (commit messages and the key hunks).

```json
{"tool": "canon-pick", "essays": [
  {"essay": "boundary-discipline.md", "title": "Boundary discipline", "probability": 0.62},
  {"essay": "tracer-bullets.md", "title": "Tracer bullets", "probability": 0.26}],
 "probabilities": {"boundary-discipline": 0.62, "tracer-bullets": 0.26, "prove-it-works": 0.07, "none": 0.01}}
```

## locate

The line of a file a claim or question is about, following TypeSafe's line-search cookbook: one
Choice over the numbered lines, and one Noul for whether the file addresses the claim at all. Files
over 250 lines take two passes: a Choice over 250-line windows, then over the lines of the chosen
window. `found` is true when `exists` is at least 0.7. Measured on 26 cases over six files, one of
621 lines: 17 of 18 claims anchored to an accepted line, every present claim found, and every
absent claim called absent.

Input: `claim` and `file`, with optional `start` and `end` (1-based, inclusive), one claim a call
(`jev.py locate claim='skeptic returns null' file=workflows/review-changes.js`), or a batch as
`queries` in a JSON file passed with `--input`. Paths are relative to `repo` (default the working directory). A range over 90,000
characters is refused with exit 2, since Jev's state holds about 32k tokens: pass `start` and `end`.

```json
{"tool": "locate", "locations": [
  {"claim": "What happens when the skeptic agent returns null?", "file": "workflows/review-changes.js",
   "line": 196, "text": "  const cast = votes.filter(Boolean)", "probability": 0.51, "exists": 0.94,
   "found": true, "alternatives": [{"line": 199, "probability": 0.3}, {"line": 198, "probability": 0.1}]}]}
```
