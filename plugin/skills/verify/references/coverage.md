# Coverage by stack

Depth for `compost:verify` step 3. The gate is 100% line coverage, measured with the stack's own
tool as `docs/agents/testing.md` records it.

| Stack | Measure | Propose an exclusion as |
|---|---|---|
| Python (coverage.py) | `uv run pytest --cov --cov-report=term-missing --cov-fail-under=100` | `exclude_also`, or `pragma: no cover` on the line |
| Go | `go test -coverprofile` | no pragma: filter the profile and record the pattern in `testing.md` |
| JS/TS | `vitest --coverage` | `/* c8 ignore next */` or `/* istanbul ignore next */` |
| Rust | `cargo llvm-cov` | `--ignore-filename-regex` |
| JVM | JaCoCo (`./gradlew jacocoTestReport`, `mvn jacoco:report`) | JaCoCo `excludes` |

Jev's `test-value` takes the missing lines as a coverage.py JSON report (`--cov-report=json`) for
Python, or as `{file, lines}` read from the other tool's report.
