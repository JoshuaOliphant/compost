# ABOUTME: Lists every edit a branch makes to the checks that judge it, for compost:verify: changed gate files, added
# ABOUTME: weakeners, removed assertions and test functions, as JSON. Exits 1 with changes. Stdlib only; reads git.
import argparse
import codecs
import configparser
import json
import re
from difflib import SequenceMatcher
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

PERMISSIONS, HOOKS = "permission rules", "Claude Code hooks"
# Files whose content defines a gate: change one and the check that judges the branch changed too.
GATE_FILES = (
    (re.compile(r"(^|/)docs/agents/testing\.md$"), "recorded gates"),
    (re.compile(r"(^|/)REVIEW\.md$"), "review guide"),
    (re.compile(r"(^|/)scripts/verify[^/]*$"), "verify command"),
    (re.compile(r"(^|/)\.github/workflows/"), "CI workflow"),
    (re.compile(r"(^|/)\.pre-commit-config\.ya?ml$"), "pre-commit"),
    (
        re.compile(r"(^|/)(\.?ruff\.toml|pytest\.ini|tox\.ini|setup\.cfg|\.coveragerc(\.toml)?|\.?mypy\.ini)$"),
        "lint/test config",
    ),
    # JS and TS runners, linters, and coverage tools keep thresholds and ignores in their own configs.
    (
        re.compile(
            r"(^|/)((jest|vitest|playwright|karma)\.config\.[cm]?[jt]s|\.eslintrc(\.\w+)?|eslint\.config\.[cm]?[jt]s|\.nycrc(\.\w+)?|\.c8rc(\.\w+)?)$"
        ),
        "lint/test config",
    ),
    (re.compile(r"(^|/)conftest\.py$"), "test fixtures/collection"),
    (re.compile(r"(^|/)\.claude/hooks/"), HOOKS),
)
# Claude Code's committed settings hold a repo's locks and hooks beside everything else, so only those count.
SETTINGS = re.compile(r"(^|/)\.claude/settings\.json$")
RULE_LISTS = ("deny", "ask", "allow")
HOOK_SETTINGS = ("hooks", "disableAllHooks")
GATE_CONFIG = "lint/test config"
# pyproject.toml holds gates beside everything else, so only a change inside one of these tables counts.
PYPROJECT_GATES = ("tool.coverage", "tool.pytest", "tool.ruff", "tool.mypy", "tool.ty", "tool.pyright")
SLEEP = "sleep/retry in a test"
COVERAGE_EXCLUSION = "coverage exclusion"
# Files that can tell coverage.py what to exclude, by name, at any depth.
COVERAGE_CONFIGS = {"pyproject.toml", ".coveragerc.toml", ".coveragerc", "setup.cfg", "tox.ini"}
# Added lines that weaken a check in place. `\bxit\(` keeps `exit(` from reading as a skipped Jasmine test.
WEAKENERS = (
    (re.compile(r"pragma:\s*no cover|istanbul ignore|\b[cv]8 ignore"), COVERAGE_EXCLUSION),
    (re.compile(r"#\s*noqa|eslint-disable|biome-ignore|nosemgrep|//\s*nolint"), "lint suppression"),
    (re.compile(r"#\s*type:\s*ignore|@ts-(ignore|nocheck|expect-error)"), "type suppression"),
    (
        re.compile(
            r"@pytest\.mark\.(skip|xfail)|pytest\.skip\(|\bx(it|describe|test)\(|\b(it|describe|test)\.(skip|todo)\b"
            r"|\bt\.Skip(Now|f)?\(|@Disabled\b|#\[ignore\b"
        ),
        "skipped test",
    ),
    (re.compile(r"fail_under\s*=|--cov-fail-under"), "coverage threshold"),
    (re.compile(r"exclude_also|omit\s*="), "coverage exclusion config"),
    (re.compile(r"\b(per-file-ignores|extend-ignore|ignore\s*=)"), "lint ignore config"),
    (re.compile(r"time\.sleep\(|\bretry\b|flaky|reruns"), SLEEP),
)
# Prose can name a weakener without applying one.
DOCS = {".md", ".rst", ".txt"}
TEST_PATH = re.compile(r"(^|/)tests?/|(^|/)test_[^/]*\.py$|_test\.py$|\.test\.")
TEST_DEF = re.compile(r"^\s*(?:async\s+)?def (test_\w+)")
# A line that checks something in a test: Python's assert and unittest's assert*, JS expect()/should, Go's testify
# require and t.Error/t.Fatal. A comment, or a test name that says "should", checks nothing.
ASSERTION = re.compile(
    r"\bassert(\w*\s*\(|\s|\.)|\bexpect\s*\(|\.should\b|\bshould\.|\brequire\.\w+\(|\bt\.(Error|Fatal)f?\("
)
COMMENT = re.compile(r"^\s*(#|//|/?\*)")
ASSERTION_REMOVED = "assertion removed"
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
TABLE = re.compile(r"^\s*\[\[?\s*([^\]\s]+)\s*\]\]?")


class GateDriftError(Exception):
    pass


@dataclass(frozen=True)
class GateChange:
    kind: str
    path: str
    detail: str


def header_path(raw: str) -> str:
    """The path in a `--- a/<path>` or `+++ b/<path>` header: git ends a name holding a space with a tab, and C-quotes
    a name holding a quote, a backslash, or a control character."""
    raw = raw.rstrip("\t")
    if raw == "/dev/null":
        return ""
    if raw.startswith('"'):
        raw = codecs.escape_decode(raw[1:-1].encode())[0].decode()
    return raw[2:]


def drift(repo, base: str, head: str) -> list[GateChange]:
    """Every change in what `head` changed since its merge-base with `base`, so commits the base gained since are not
    the branch's: changed gate files first, then added weakeners in diff order, gate tables changed in a
    pyproject.toml, test files left with fewer assertions than before, and test functions removed from a file that
    does not define them again."""
    fork = _git(repo, "merge-base", base, head).strip()
    exclusions = repo_exclusions(repo, head)
    paths = _git(repo, "diff", "--name-only", "--no-renames", "-z", fork, head).split("\0")
    changes = [GateChange(kind, path, "file changed") for path in paths if (kind := gate_file(path))]
    for path in filter(SETTINGS.search, paths):
        changes += settings_changes(path, settings_at(repo, fork, path), settings_at(repo, head, path))
    diff = _git(repo, "diff", "-U0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", fork, head)
    return changes + line_changes(
        diff, lambda side, path: _git(repo, "show", f"{fork if side == '-' else head}:{path}"), exclusions
    )


def settings_at(repo, ref: str, path: str) -> dict:
    """The settings as `ref` holds them, {} for a file it lacks or one that Claude Code couldn't read either."""
    if not _git(repo, "ls-tree", "--full-tree", ref, "--", path):
        return {}
    try:
        found = json.loads(_git(repo, "show", f"{ref}:{path}"))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def settings_changes(path: str, before: dict, after: dict) -> list[GateChange]:
    """Each rule a settings file gained or lost, any other permission setting that changed, and its hooks when they did."""
    old, new = (subtable(settings, "permissions") for settings in (before, after))
    changes = []
    for name in RULE_LISTS:
        had, has = strings(old.get(name)), strings(new.get(name))
        changes += [GateChange(PERMISSIONS, path, f"removed {name} {rule}") for rule in had if rule not in has]
        changes += [GateChange(PERMISSIONS, path, f"added {name} {rule}") for rule in has if rule not in had]
    for name in sorted({*old, *new} - {*RULE_LISTS}):
        if old.get(name) != new.get(name):
            changes.append(GateChange(PERMISSIONS, path, f"{name} changed"))
    changes += [
        GateChange(HOOKS, path, f"{name} changed") for name in HOOK_SETTINGS if before.get(name) != after.get(name)
    ]
    return changes


def repo_exclusions(repo, head: str) -> list[re.Pattern]:
    """The patterns the coverage configs tracked at `head` add to what coverage excludes. A config or pattern that
    won't parse excludes nothing, since coverage.py stops on it too."""
    exclusions = []
    for path in _git(repo, "ls-tree", "-r", "-z", "--name-only", head).split("\0"):
        name = PurePosixPath(path).name
        if name not in COVERAGE_CONFIGS:
            continue
        for marker in exclusion_markers(name, _git(repo, "show", f"{head}:{path}")):
            try:
                exclusions.append(re.compile(marker))
            except re.error:
                continue
    return exclusions


def exclusion_markers(name: str, text: str) -> list[str]:
    """The regexes one coverage config adds to coverage.py's excluded lines: its report's exclude_lines and
    exclude_also, and the pragma names coverage-conditional-plugin's rules define, which that plugin appends to
    exclude_lines as they are. Values of a type coverage.py would reject add nothing."""
    if name.endswith(".toml"):
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return []
        # coverage.py reads [tool.coverage.x], and in a .coveragerc.toml then [x].
        roots = [subtable(subtable(data, "tool"), "coverage")] + ([data] if name == ".coveragerc.toml" else [])

        def section(key: str) -> dict:
            return next((root[key] for root in roots if isinstance(root.get(key), dict)), {})

        report = section("report")
        rules = section("coverage_conditional_plugin").get("rules")
        names = ini_rule_markers(rules) if isinstance(rules, str) else list(rules) if isinstance(rules, dict) else []
        return [*strings(report.get("exclude_lines")), *strings(report.get("exclude_also")), *names]
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(text)
    except configparser.Error:
        return []
    # coverage.py reads a .coveragerc's [coverage:x] before its [x], and only [coverage:x] elsewhere.
    prefixes = ("coverage:", "") if name == ".coveragerc" else ("coverage:",)

    def option(section: str, key: str) -> str:
        return next((parser.get(p + section, key) for p in prefixes if parser.has_option(p + section, key)), "")

    lines = [*option("report", "exclude_lines").splitlines(), *option("report", "exclude_also").splitlines()]
    return [line.strip() for line in lines if line.strip()] + ini_rule_markers(
        option("coverage_conditional_plugin", "rules")
    )


def subtable(data: dict, key: str) -> dict:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def strings(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def ini_rule_markers(rules: str) -> list[str]:
    """The pragma names in coverage-conditional-plugin's INI form, one `"<condition>": <name>` per line."""
    return [line.rsplit(":", 1)[1].strip() for line in rules.splitlines() if ":" in line]


def gate_file(path: str) -> str | None:
    return next((kind for pattern, kind in GATE_FILES if pattern.search(path)), None)


def weakeners(path: str, line: str, exclusions: list[re.Pattern]) -> list[str]:
    """The weakeners an added line applies. A repo's own exclusion patterns don't count on the config lines that
    define them, which the gate config change already reports."""
    file = PurePosixPath(path)
    if file.suffix in DOCS:
        return []
    in_test = bool(TEST_PATH.search(path))
    kinds = [kind for pattern, kind in WEAKENERS if (in_test or kind != SLEEP) and pattern.search(line)]
    if file.name not in COVERAGE_CONFIGS and any(pattern.search(line) for pattern in exclusions):
        kinds.append(COVERAGE_EXCLUSION)
    return list(dict.fromkeys(kinds))


def unmatched(sides: dict[str, list[tuple[str, str]]]) -> str:
    """Where the first removed assertion is that no added one replaced: each added line takes its closest removed one."""
    left = list(sides["-"])
    for _, body in sides["+"]:
        left.remove(max(left, key=lambda old: SequenceMatcher(None, old[1], body).ratio()))
    return left[0][0]


def checks(path: str, line: str) -> bool:
    """Whether `line` is an assertion in a test file, not prose or a comment about one."""
    return (
        bool(TEST_PATH.search(path))
        and PurePosixPath(path).suffix not in DOCS
        and not COMMENT.match(line)
        and bool(ASSERTION.search(line))
    )


def line_changes(diff: str, show: Callable[[str, str], str], exclusions: list[re.Pattern]) -> list[GateChange]:
    """Changes in a `git diff -U0`; `show(side, path)` returns the file before ("-") or after ("+") the change, and
    `exclusions` are the repo's own coverage exclusion patterns."""
    changes: list[GateChange] = []
    tables: dict[tuple[str, str], None] = {}
    removed: dict[str, list[str]] = {}
    added: dict[str, set[str]] = {}
    texts: dict[tuple[str, str], list[str]] = {}
    asserts: dict[str, dict[str, list[tuple[str, str]]]] = {}
    paths = {"-": "", "+": ""}
    numbers = {"-": 0, "+": 0}
    in_header = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_header, paths = True, {"-": "", "+": ""}
            continue
        if in_header and line[:4] in ("--- ", "+++ "):
            paths[line[0]] = header_path(line[4:])
            continue
        if hunk := HUNK.match(line):
            in_header = False
            numbers = {"-": int(hunk[1]), "+": int(hunk[2])}
            continue
        side = line[:1]
        if in_header or side not in numbers:
            continue
        path = paths["+"] or paths["-"]
        number = numbers[side]
        numbers[side] += 1
        body = line[1:]
        if side == "+":
            changes += [GateChange(kind, path, body.strip()[:120]) for kind in weakeners(path, body, exclusions)]
        if PurePosixPath(path).name == "pyproject.toml" and body.strip():
            if (side, path) not in texts:
                texts[side, path] = show(side, paths[side]).splitlines()
            table = table_at(texts[side, path], number)
            if any(table == gate or table.startswith(gate + ".") for gate in PYPROJECT_GATES):
                tables[path, table] = None
        if checks(path, body) and paths["+"]:
            asserts.setdefault(path, {"-": [], "+": []})[side].append((f"{paths[side]}:{number}", body.strip()))
        if TEST_PATH.search(path) and (test := TEST_DEF.match(body)):
            if side == "-":
                removed.setdefault(path, []).append(test[1])
            else:
                added.setdefault(path, set()).add(test[1])
    changes += [GateChange(GATE_CONFIG, path, f"[{table}] changed") for path, table in tables]
    for path, sides in asserts.items():
        if (dropped := len(sides["-"]) - len(sides["+"])) > 0:
            changes.append(GateChange(ASSERTION_REMOVED, path, f"{dropped} fewer, first removed at {unmatched(sides)}"))
    for path, names in removed.items():
        changes += [
            GateChange("test removed or renamed", path, name)
            for name in dict.fromkeys(names)
            if name not in added.get(path, ())
        ]
    return changes


def table_at(lines: list[str], number: int) -> str:
    """The TOML table that line `number` (1-based) sits in; "" above the first header."""
    table = ""
    for line in lines[:number]:
        if header := TABLE.match(line):
            table = header[1]
    return table


def history(repo) -> list[dict]:
    """drift over every merged pull request on the first-parent line, newest first: merge^1 against merge^2."""
    report = []
    for row in _git(repo, "log", "--merges", "--first-parent", "--format=%H %s").splitlines():
        sha, _, subject = row.partition(" ")
        if not subject.startswith("Merge pull request"):
            continue
        try:
            changes = drift(repo, f"{sha}^1", f"{sha}^2")
        except GateDriftError as error:
            report.append({"merge": sha, "subject": subject, "error": str(error)})
            continue
        report.append({"merge": sha, "subject": subject, "changes": [asdict(change) for change in changes]})
    return report


def _git(repo, *args: str) -> str:
    command = ["git", "-C", str(repo), "-c", "core.quotePath=false", *args]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise GateDriftError(f"git {args[0]} failed in {repo}: {result.stderr.strip()}")
    return result.stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List every edit a branch makes to the checks that judge it.")
    parser.add_argument("base", nargs="?", help="the branch's base, such as origin/main")
    parser.add_argument("head", nargs="?", help="the branch's head, such as HEAD")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--history", action="store_true", help="scan every merged pull request instead")
    args = parser.parse_args(argv)
    if not args.history and not (args.base and args.head):
        parser.error("give <base> <head>, or --history")
    try:
        if args.history:
            report = history(args.repo)
            found = any(row.get("changes") for row in report)
        else:
            report = [asdict(change) for change in drift(args.repo, args.base, args.head)]
            found = bool(report)
    except GateDriftError as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
