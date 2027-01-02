# Jev calls in verify

Two checks in verify go to Jev first: whether a coverage gap is worth a test, and whether the
report's claims are backed by the output you captured. Jev is a typed model that answers in a second or two for a fraction of a cent.
Run:

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> key=value ...
```

Pass the input as arguments, not a file: `key=value` sets a string, `key:=value` a number or
boolean (`start:=40`), and a repeated key builds a list. Quote values that hold spaces. Keep the
command free of `$(...)`, `>` redirects, heredocs and braces: Claude Code's permission checks refuse
those outside bypass mode, and a refused call quietly becomes the manual fallback.
An input with a list of objects goes in a JSON file written with your file tool, passed as `--input <file>`.

Exit 0 prints the judgment as JSON. Exit 2 means the input is malformed: fix it. Exit 3 means Jev
is unavailable (no key, or the API failed): do the check by hand as the step describes. Jev grades
what you hand it and never writes the report; the raw probability or score sits beside each
decision so you can overrule it out loud.

## test-value (step 3)

Input: the repo root and either the coverage report (`coverage json -o coverage.json --fail-under 0`, or
`pytest --cov-report=json`) or explicit lines. Consecutive missing lines become one block, shown to
Jev with four lines of context; for Python, also the definition that holds them. Other stacks pass
`uncovered`, read from their own report: a Go profile line
`example.com/shop/cart/cart.go:12.2,14.3 2 0` (count 0) is lines 12 to 14 of `cart/cart.go`, once
the module path from `go.mod` (`example.com/shop/`) is stripped; `cargo llvm-cov --json`, `c8`/`vitest --coverage` (`coverage-final.json`),
and JaCoCo XML list missed lines per file the same way. Give `file` relative to `repo`.

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py test-value repo=. coverage=coverage.json
```

`uncovered` is a list of objects, so it goes in a file passed with `--input`:

```json
{"repo": ".", "uncovered": [{"file": "scripts/pile.py", "lines": [208, 209]}]}
```

Output: `score` runs from 0 (a test would prove nothing: a `__main__` guard, a constant, an
exception class, a framework hand-off) to 3 (it guards behavior a user depends on). Below 1.5 the
`decision` is `exclude`, and `exclude` lists those blocks as `file:first-last`: that is the proposed
exclusion to bring to the user. Every `test` block goes back to the [build steps](../../implement/references/build-steps.md).

```json
{"blocks": [
  {"file": "scripts/pile.py", "lines": [208, 209], "decision": "exclude", "score": 0.03,
   "probabilities": {"0": "...one per level"}},
  {"file": "scripts/pile.py", "lines": [153, 153], "decision": "test", "score": 2.12,
   "probabilities": {"0": "..."}}],
 "exclude": ["scripts/pile.py:208-209"]}
```

Measured on 24 real blocks from compost and skill-atlas: every block sorted right at 1.5, with no
block between 1.24 and 2.02.

## claim-backed (step 10)

Input: each claim the report will make, with the output of the command that backs it, inline or
as a file you saved with `| tee`. Long output is clipped to its first 2,000 and last 8,000
characters, where the summary lines sit.

One claim a call:

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py claim-backed claim='154 passed, coverage 100%' output_file=verify-pytest.txt
```

or every claim at once as `claims`, a list of `{claim, output}` or `{claim, output_file}`, in a file passed with `--input`.

Output: `backed` per claim with Jev's `probability` (true at 0.5 or more); `unbacked` lists the
claims to fix or drop before you say done.

```json
{"claims": [{"claim": "154 passed, coverage 100%", "backed": false, "probability": 0.08},
            {"claim": "ruff clean", "backed": true, "probability": 0.65}],
 "unbacked": ["154 passed, coverage 100%"]}
```

Measured on 22 claims over real pytest, ruff, node, and build output: all 22 right at 0.5.
