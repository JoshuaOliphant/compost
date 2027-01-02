# Jev calls in the build steps

Two judgments in the [build steps](build-steps.md) go to Jev first: where each acceptance criterion's test belongs, and whether
a test you added re-covers one that already exists. Jev is a typed model that answers in a second
or two for a fraction of a cent. Run:

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py <tool> key=value ...
```

Pass the input as arguments, not a file: `key=value` sets a string, `key:=value` a number or
boolean (`start:=40`), and a repeated key builds a list. Quote values that hold spaces. Keep the
command free of `$(...)`, `>` redirects, heredocs and braces: Claude Code's permission checks refuse
those outside bypass mode, and a refused call quietly becomes the manual fallback.
An input with a list of objects goes in a JSON file written with your file tool, passed as `--input <file>`.

Exit 0 prints the judgment as JSON. Exit 2 means the input is malformed: fix it, unless find-test
says `no tests found`, which means Jev cannot read this suite (or it has no tests yet): do the step
by hand. duplicate-test never exits 2 for that; it returns `"tests": []`, and a new test missing
from that list (a doctest, say) means the same. Exit 3 means Jev
is unavailable (no key, or the API failed): do the step by hand as the step describes. Jev only
picks among tests the code lists and checks pairs the code chose; you still write every test, and
the raw probabilities sit beside each decision so you can overrule it out loud.

## find-test (step 4, and `compost:diagnose` step 4)

Input: the repo root (node ids come back relative to it) and one criterion per AC-N, with its
Given/When/Then. Tests are found by reading the source, so no test runner is needed:

| Stack | Test files | Tests | Node id |
|---|---|---|---|
| Python | `test_*.py`, `*_test.py` | `test_*` functions, methods of `Test*` and `TestCase` classes | `tests/test_x.py::TestX::test_y` |
| JS/TS | `*.test.*`, `*.spec.*` in `js`, `mjs`, `cjs`, `ts`, `mts`, `cts`, `tsx`, `jsx` | `test(...)` and `it(...)` calls | `web/x.test.ts::sorts by title` |
| Go | `*_test.go` | `Test*`, `Example*`, `Fuzz*` functions and suite methods, as `go test` names them (not `TestMain`, not `Testable`) | `cart/cart_test.go::TestTotal` |
| Rust | any `.rs` outside `target/` | functions under `#[test]`, `#[tokio::test]`, `#[rstest]`, with their `mod` path | `src/cart.rs::tests::empty_totals_zero` |
| Java, Kotlin (JUnit) | `Test*`, `*Test`, `*Tests`, `*TestCase`, `*IT` (`.java` or `.kt`) | methods under `@Test`, `@ParameterizedTest`, `@RepeatedTest`, `@TestFactory` | `src/test/java/CartTest.java::positive` |

Kotest and Spek specs (DSL, no `@Test`) are not read. A testify suite method comes back as
`file::TestX`, which matches but is not a `go test -run` id (that is `TestSuite/TestX`). Any other
stack (Ruby, Elixir, C#, shell) gives `no tests found`: skip the Jev test tools for it
and say so in one line, as step 4 says. A Go subtest (`t.Run("case", ...)`) or a table row
is not its own node; pass the enclosing function and name the case in the AC table. Two
tests that read as one id in a file (same-named methods on two Go suites or `@Nested` classes)
come back as `name` and `name#2`.

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py find-test repo=. \
  criteria='AC-2: Given pile.toml names a source whose license is empty, When pile.py loads it, Then it fails naming the license field.' \
  criteria='AC-3: Given a pile.toml source with role vendored, When pile.py loads it, Then it fails listing the allowed roles.'
```

Output: one placement per criterion. `action: "extend"` means the chosen test already exercises the
behavior (rule 1 or 2 of step 4: change its expectation or add its row). `"add-beside"` means write
the new case next to `test`, on its fixtures (rule 2 or 3). `covered` is Jev's probability that
`test` already exercises the criterion; code extends at 0.7 or more. `alternatives` are the next
two candidates when `test` looks wrong to you.

```json
{"placements": [
  {"criterion": "AC-2: ...license is empty...", "action": "add-beside",
   "test": "tests/test_pile.py::test_load_names_what_is_wrong_with_the_file", "confidence": 0.88, "covered": 0.06,
   "alternatives": ["tests/test_pile.py::test_load_reads_sources_with_their_feeds", "..."]},
  {"criterion": "AC-3: ...role vendored...", "action": "extend",
   "test": "tests/test_pile.py::test_load_names_what_is_wrong_with_the_file", "confidence": 0.97, "covered": 0.88,
   "alternatives": ["..."]}]}
```

Here AC-2 is a new row in that parametrized table and AC-3 is already one of its rows. Measured on
34 criteria over skill-atlas's and compost's suites: the right test first for 33, in the top three
for all 34, and the extend call right for 33.

## duplicate-test (step 11, before committing)

Input: the repo root and the base ref the change started from. Every test added or changed since
`base` (working tree included) is paired with its five nearest tests by shared words, and Jev
judges each pair.

```sh
uv run ${CLAUDE_PLUGIN_ROOT}/scripts/jev.py duplicate-test repo=. base=main
```

Output: per added or changed test, `recommendation` is `"keep"` or `"fold into <node id>"`, with
the pairs at or above 0.5 in `duplicates` and all five in `neighbours`.

```json
{"base": "main", "tests": [
  {"test": "tests/test_pile.py::test_role_outside_the_allowed_set_is_rejected", "status": "added",
   "recommendation": "fold into tests/test_pile.py::test_load_names_what_is_wrong_with_the_file",
   "duplicates": [{"test": "tests/test_pile.py::test_load_names_what_is_wrong_with_the_file",
                   "same_behavior": 0.78, "similarity": 0.41}],
   "neighbours": ["...five pairs..."]}]}
```

Fold each flagged test into the named one as a row or an assertion, then delete it; a recommendation
you disagree with gets one line in the commit message saying why the test stays. Measured on 23
labeled pairs (10 duplicates, 13 near neighbours that test something else): all 23 right at 0.5.
