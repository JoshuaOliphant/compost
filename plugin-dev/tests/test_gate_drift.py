# ABOUTME: Tests gate_drift.py against real git repos: which changed files and added lines count as edits to the
# ABOUTME: checks that judge a branch, which removed tests it reports, its JSON and exit codes, and the merged-PR scan.
import json
import shutil
from pathlib import Path

import gate_drift
import pytest
from conftest import commit, run_git


@pytest.fixture(scope="module")
def repo_template(tmp_path_factory):
    root = tmp_path_factory.mktemp("gate-drift") / "repo"
    root.mkdir()
    run_git(root, "init", "-q", "-b", "main")
    run_git(root, "config", "user.email", "t@example.com")
    run_git(root, "config", "user.name", "Tester")
    run_git(root, "config", "commit.gpgsign", "false")
    commit(root, {"README.md": "hello\n"}, "root")
    return root


@pytest.fixture
def repo(tmp_path, repo_template):
    """A repo with one commit on main, copied per test from one built once for the module."""
    return Path(shutil.copytree(repo_template, tmp_path / "repo", symlinks=True))


def changed(repo, files: dict[str, str]) -> list[tuple[str, str, str]]:
    """The changes for one commit on top of HEAD that writes `files`."""
    base = run_git(repo, "rev-parse", "HEAD")
    head = commit(repo, files, "change")
    return [(change.kind, change.path, change.detail) for change in gate_drift.drift(repo, base, head)]


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("docs/agents/testing.md", "recorded gates"),
        ("REVIEW.md", "review guide"),
        ("scripts/verify", "verify command"),
        ("scripts/verify.sh", "verify command"),
        (".github/workflows/ci.yml", "CI workflow"),
        (".github/workflows/compost-ready.yml", "CI workflow"),
        (".pre-commit-config.yaml", "pre-commit"),
        ("ruff.toml", "lint/test config"),
        (".ruff.toml", "lint/test config"),
        ("pytest.ini", "lint/test config"),
        ("tox.ini", "lint/test config"),
        ("setup.cfg", "lint/test config"),
        (".coveragerc", "lint/test config"),
        (".coveragerc.toml", "lint/test config"),
        ("mypy.ini", "lint/test config"),
        ("jest.config.js", "lint/test config"),
        ("vitest.config.ts", "lint/test config"),
        ("playwright.config.ts", "lint/test config"),
        (".eslintrc.json", "lint/test config"),
        ("eslint.config.mjs", "lint/test config"),
        (".nycrc", "lint/test config"),
        (".c8rc.json", "lint/test config"),
        ("plugin/tests/conftest.py", "test fixtures/collection"),
        (".claude/hooks/check.sh", "Claude Code hooks"),
    ],
)
def test_a_changed_gate_file_is_a_gate_change(repo, path, kind):
    assert changed(repo, {path: "x\n"}) == [(kind, path, "file changed")]


@pytest.mark.parametrize("workflow", ["ci.yml", "compost-ready.yml"])
def test_a_deleted_gate_file_is_a_gate_change(repo, workflow):
    commit(repo, {f".github/workflows/{workflow}": "on: push\n"}, "ci")
    base = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "rm", "-q", f".github/workflows/{workflow}")
    run_git(repo, "commit", "-q", "-m", "drop ci")

    assert [change.kind for change in gate_drift.drift(repo, base, "HEAD")] == ["CI workflow"]


@pytest.mark.parametrize(
    ("path", "line", "kind"),
    [
        ("src/app.py", "x = 1  # pragma: no cover", "coverage exclusion"),
        ("src/app.py", "import os  # noqa: F401", "lint suppression"),
        ("src/app.py", "y = f()  # type: ignore[arg-type]", "type suppression"),
        ("tests/test_app.py", "@pytest.mark.skip(reason='later')", "skipped test"),
        ("tests/test_app.py", "@pytest.mark.xfail", "skipped test"),
        ("tests/test_app.py", "    pytest.skip('no key')", "skipped test"),
        ("web/app.test.js", "xit('renders', () => {})", "skipped test"),
        ("web/app.test.js", "it.skip('renders', () => {})", "skipped test"),
        ("web/app.test.ts", "describe.skip('cart', () => {})", "skipped test"),
        ("web/app.test.ts", "xdescribe('cart', () => {})", "skipped test"),
        ("web/app.test.ts", "test.todo('refunds')", "skipped test"),
        ("pkg/cart_test.go", '\tt.Skip("flaky on CI")', "skipped test"),
        ("src/test/java/CartTest.java", "    @Disabled", "skipped test"),
        ("tests/cart.rs", "#[ignore]", "skipped test"),
        ("tests/cart.rs", '#[ignore = "slow"]', "skipped test"),
        ("web/cart.ts", "// @ts-ignore", "type suppression"),
        ("web/cart.ts", "// @ts-expect-error", "type suppression"),
        ("web/cart.ts", "/* eslint-disable no-console */", "lint suppression"),
        ("web/cart.ts", "// biome-ignore lint/style: legacy", "lint suppression"),
        ("pkg/cart.go", "x := f() //nolint:errcheck", "lint suppression"),
        ("web/cart.ts", "/* istanbul ignore next */", "coverage exclusion"),
        ("web/cart.ts", "/* c8 ignore next */", "coverage exclusion"),
        ("pyproject.toml", "fail_under = 90", "coverage threshold"),
        ("Makefile", "\tpytest --cov-fail-under=80", "coverage threshold"),
        (".coveragerc", "exclude_also = ['def __repr__']", "coverage exclusion config"),
        (".coveragerc", "omit = src/legacy/*", "coverage exclusion config"),
        ("ruff.toml", 'per-file-ignores = {"x.py" = ["E501"]}', "lint ignore config"),
        ("ruff.toml", 'extend-ignore = ["E501"]', "lint ignore config"),
        ("tests/test_app.py", "    time.sleep(2)", "sleep/retry in a test"),
        ("tests/test_app.py", "@retry(times=3)", "sleep/retry in a test"),
        ("tests/test_app.py", "@pytest.mark.flaky(reruns=3)", "sleep/retry in a test"),
        ("my tests/test_app.py", "    time.sleep(2)", "sleep/retry in a test"),
        ("tests/test_café.py", "    time.sleep(2)", "sleep/retry in a test"),
        ('tests/test_"q".py', "    time.sleep(2)", "sleep/retry in a test"),
    ],
)
def test_an_added_weakener_is_a_gate_change(repo, path, line, kind):
    assert (kind, path, line.strip()) in changed(repo, {path: f"{line}\n"})


@pytest.mark.parametrize(
    ("path", "line"),
    [
        pytest.param("src/app.py", "    time.sleep(2)", id="sleep-outside-a-test"),
        pytest.param("tests/test_app.py", "    sys.exit(main())", id="exit-is-not-xit"),
        pytest.param("tests/test_app.py", "    os._exit(0)", id="underscore-exit-is-not-xit"),
        pytest.param("plugin/skills/verify/SKILL.md", "a `pragma: no cover` on that line", id="prose-in-a-doc"),
        pytest.param("src/app.py", "total = 1", id="plain-code"),
        pytest.param("web/cart.ts", "const describeSkip = 1", id="a-name-with-skip"),
        pytest.param("pkg/cart.go", "t.Skipped()", id="go-skipped-query"),
    ],
)
def test_a_line_that_weakens_nothing_is_no_gate_change(repo, path, line):
    assert changed(repo, {path: f"{line}\n"}) == []


def test_a_removed_weakener_is_no_gate_change(repo):
    commit(repo, {"src/app.py": "import os  # noqa: F401\n"}, "suppress")

    assert changed(repo, {"src/app.py": "import os\n"}) == []


def test_a_removed_test_is_a_gate_change_unless_the_same_file_defines_it_again(repo):
    commit(
        repo,
        {
            "tests/test_app.py": "def test_kept():\n    pass\n\n\nasync def test_dropped():\n    pass\n",
            "tests/test_moved.py": "class TestX:\n    def test_moved(self):\n        pass\n",
            "src/app.py": "def test_helper():\n    pass\n",
        },
        "tests",
    )

    changes = changed(
        repo,
        {
            "tests/test_app.py": "def test_kept(tmp_path):\n    pass\n",
            "tests/test_moved.py": "",
            "tests/test_other.py": "def test_moved():\n    pass\n",
            "src/app.py": "",
        },
    )

    assert changes == [
        ("test removed or renamed", "tests/test_app.py", "test_dropped"),
        ("test removed or renamed", "tests/test_moved.py", "test_moved"),
    ]


def test_a_test_file_left_with_fewer_assertions_is_a_gate_change(repo):
    before = "def test_total():\n    assert total([]) == 0\n    assert total([2]) == 2\n    assert total([2, 3]) == 5\n"
    commit(repo, {"tests/test_cart.py": before, "web/cart.test.ts": "expect(a).toBe(1)\nexpect(b).toBe(2)\n"}, "tests")
    after = "def test_total():\n    assert total([]) == 0\n    assert total([2]) == 4\n"

    assert changed(
        repo, {"tests/test_cart.py": after, "web/cart.test.ts": "expect(a).toBe(1)\nexpect(b).toBe(3)\n"}
    ) == [("assertion removed", "tests/test_cart.py", "1 fewer, first removed at tests/test_cart.py:4")]


def test_prose_and_comments_that_mention_a_check_are_not_assertions(repo):
    before = "it('should total', () => {\n  // expect a total\n  expect(total([])).toBe(0)\n})\n"
    commit(repo, {"web/cart.test.ts": before, "tests/README.md": "Each test should assert one thing.\n"}, "tests")
    after = "it('totals', () => {\n  expect(total([])).toBe(0)\n})\n"

    assert changed(repo, {"web/cart.test.ts": after, "tests/README.md": "One check per test.\n"}) == []


def test_a_deleted_test_file_reports_each_of_its_tests(repo):
    commit(repo, {"tests/test_gone.py": "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n"}, "tests")
    base = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "rm", "-q", "tests/test_gone.py")
    run_git(repo, "commit", "-q", "-m", "drop")

    assert [(change.path, change.detail) for change in gate_drift.drift(repo, base, "HEAD")] == [
        ("tests/test_gone.py", "test_a"),
        ("tests/test_gone.py", "test_b"),
    ]


PYPROJECT = """[project]
name = "app"
version = "1.0.0"

[tool.coverage.report]
fail_under = 100
show_missing = true

[[tool.mypy.overrides]]
module = "x"

[tool.ruff]
line-length = 120
"""


@pytest.mark.parametrize(
    ("old", "new", "sections"),
    [
        pytest.param('version = "1.0.0"', 'version = "1.1.0"', [], id="project-table-is-not-a-gate"),
        pytest.param("show_missing = true", "show_missing = false", ["tool.coverage.report"], id="coverage"),
        pytest.param("line-length = 120\n", "", ["tool.ruff"], id="removed-gate-line"),
        pytest.param('module = "x"', 'module = "y"', ["tool.mypy.overrides"], id="array-of-tables"),
        pytest.param(
            "[tool.ruff]\n",
            "[tool.pytest.ini_options]\naddopts = '-q'\n\n[tool.ruff]\n",
            ["tool.pytest.ini_options"],
            id="new-gate-section",
        ),
        pytest.param(
            "line-length = 120\n",
            "line-length = 120\n\n[project.scripts]\napp = 'app:main'\n",
            [],
            id="blank-line-before-a-new-table-is-not-the-gate-above",
        ),
    ],
)
def test_pyproject_is_a_gate_change_only_where_it_changes_a_gate_section(repo, old, new, sections):
    commit(repo, {"plugin/pyproject.toml": PYPROJECT}, "pyproject")

    changes = changed(repo, {"plugin/pyproject.toml": PYPROJECT.replace(old, new)})

    assert changes == [("lint/test config", "plugin/pyproject.toml", f"[{section}] changed") for section in sections]


@pytest.mark.parametrize(
    "config",
    [{}, {"diff.noprefix": "true"}, {"diff.mnemonicPrefix": "true"}, {"diff.srcPrefix": "x/", "diff.dstPrefix": "y/"}],
    ids=["default", "noprefix", "mnemonic", "custom-prefixes"],
)
def test_lowering_the_threshold_is_a_threshold_and_a_gate_config_change(repo, config):
    """The user's diff prefix settings never change the paths gate_drift reads."""
    for key, value in config.items():
        run_git(repo, "config", key, value)
    commit(repo, {"pyproject.toml": PYPROJECT}, "pyproject")

    assert changed(repo, {"pyproject.toml": PYPROJECT.replace("fail_under = 100", "fail_under = 90")}) == [
        ("coverage threshold", "pyproject.toml", "fail_under = 90"),
        ("lint/test config", "pyproject.toml", "[tool.coverage.report] changed"),
    ]


def test_drift_reads_from_the_merge_base_so_base_moving_on_adds_no_gate_changes(repo):
    base = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "switch", "-q", "-c", "feature")
    commit(repo, {"src/app.py": "x = 1\n"}, "feature")
    run_git(repo, "switch", "-q", "main")
    commit(repo, {"tests/conftest.py": "x\n"}, "main moves on")

    assert gate_drift.drift(repo, "main", "feature") == []
    assert gate_drift.drift(repo, base, "main") != []


LOCKED = {"permissions": {"deny": ["Edit(**/.github/workflows/**)"], "allow": ["Bash(ls:*)"]}, "model": "opus"}
STOP = {"Stop": [{"hooks": [{"type": "command", "command": "true"}]}]}


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (
            {"permissions": {"allow": ["Bash(ls:*)", "Bash(git push:*)"]}},
            [
                ("permission rules", "removed deny Edit(**/.github/workflows/**)"),
                ("permission rules", "added allow Bash(git push:*)"),
            ],
        ),
        (
            {"permissions": {**LOCKED["permissions"], "ask": ["Bash(rm:*)"], "defaultMode": "bypassPermissions"}},
            [("permission rules", "added ask Bash(rm:*)"), ("permission rules", "defaultMode changed")],
        ),
        (
            {**LOCKED, "hooks": STOP, "disableAllHooks": True},
            [("Claude Code hooks", "hooks changed"), ("Claude Code hooks", "disableAllHooks changed")],
        ),
        ({**LOCKED, "model": "haiku"}, []),
        (
            None,
            [
                ("permission rules", "removed deny Edit(**/.github/workflows/**)"),
                ("permission rules", "removed allow Bash(ls:*)"),
            ],
        ),
        (
            ["not", "settings"],
            [
                ("permission rules", "removed deny Edit(**/.github/workflows/**)"),
                ("permission rules", "removed allow Bash(ls:*)"),
            ],
        ),
    ],
    ids=[
        "a lock dropped",
        "another permission setting",
        "hooks",
        "anything else",
        "file deleted",
        "no longer settings",
    ],
)
def test_ac27_a_change_to_the_committed_permissions_or_hooks_is_a_gate_change(repo, after, expected):
    path = ".claude/settings.json"
    commit(repo, {path: json.dumps(LOCKED)}, "settings")
    if after is None:
        run_git(repo, "rm", "-q", path)
        run_git(repo, "commit", "-q", "-m", "change")
    else:
        commit(repo, {path: json.dumps(after)}, "change")
    found = gate_drift.drift(repo, "HEAD^", "HEAD")
    assert [(change.kind, change.detail) for change in found] == expected and {change.path for change in found} <= {
        path
    }


def test_ac27_a_settings_file_moved_away_still_shows_its_dropped_lock_from_any_folder(repo, monkeypatch):
    commit(
        repo, {".claude/settings.json": json.dumps(LOCKED), "src/app.py": "x = 1\n", "ruff.toml": "a = 1\n"}, "settings"
    )
    run_git(repo, "mv", ".claude/settings.json", ".claude/off.json")
    run_git(repo, "mv", "ruff.toml", "off.toml")
    run_git(repo, "commit", "-q", "-m", "move")
    monkeypatch.chdir(repo / "src")
    found = [(change.path, change.detail) for change in gate_drift.drift(".", "HEAD^", "HEAD")]
    assert (".claude/settings.json", "removed deny Edit(**/.github/workflows/**)") in found
    assert ("ruff.toml", "file changed") in found


def test_settings_a_branch_broke_read_as_every_rule_removed(repo):
    commit(repo, {".claude/settings.json": json.dumps({"permissions": {"deny": ["Edit(/x)"]}})}, "settings")
    commit(repo, {".claude/settings.json": "not json"}, "change")
    [change] = gate_drift.drift(repo, "HEAD^", "HEAD")
    assert change.detail == "removed deny Edit(/x)"


def test_main_prints_gate_changes_as_json_and_exits_1(repo, capsys):
    base = run_git(repo, "rev-parse", "HEAD")
    commit(repo, {"tests/conftest.py": "x = 1  # pragma: no cover\n"}, "change")

    assert gate_drift.main([base, "HEAD", "--repo", str(repo)]) == 1

    assert json.loads(capsys.readouterr().out) == [
        {"kind": "test fixtures/collection", "path": "tests/conftest.py", "detail": "file changed"},
        {"kind": "coverage exclusion", "path": "tests/conftest.py", "detail": "x = 1  # pragma: no cover"},
    ]


def test_main_exits_0_with_no_gate_changes(repo, capsys):
    base = run_git(repo, "rev-parse", "HEAD")
    commit(repo, {"src/app.py": "x = 1\n"}, "change")

    assert gate_drift.main([base, "HEAD", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_main_exits_2_on_a_ref_git_cannot_resolve(repo, capsys):
    assert gate_drift.main(["no-such-ref", "HEAD", "--repo", str(repo)]) == 2
    assert "git merge-base failed" in capsys.readouterr().err


def test_main_needs_a_base_and_head_without_history(capsys):
    with pytest.raises(SystemExit) as raised:
        gate_drift.main(["main"])

    assert raised.value.code == 2
    assert "give <base> <head>, or --history" in capsys.readouterr().err


CONDITIONAL_RULES = """[tool.coverage.coverage_conditional_plugin.rules]
linux-only = "sys_platform != 'linux'"
"""


@pytest.mark.parametrize(
    ("config", "text", "line"),
    [
        pytest.param("plugin-dev/pyproject.toml", CONDITIONAL_RULES, "def f():  # pragma: linux-only", id="toml-rule"),
        pytest.param(
            "pyproject.toml",
            '[tool.coverage.coverage_conditional_plugin]\nrules = """\n"sys_version_info < (3, 12)": py-lt-312\n"""\n',
            "import tomli  # pragma: py-lt-312",
            id="toml-rule-in-ini-form",
        ),
        pytest.param(
            "pyproject.toml",
            '[tool.coverage.report]\nexclude_also = ["if TYPE_CHECKING:"]\n',
            "if TYPE_CHECKING:",
            id="toml-exclude-also",
        ),
        pytest.param(
            ".coveragerc",
            "[report]\nexclude_lines =\n    raise NotImplementedError\n",
            "    raise NotImplementedError()",
            id="coveragerc",
        ),
        pytest.param(
            ".coveragerc",
            "[coverage:report]\nexclude_also =\n    if TYPE_CHECKING:\n",
            "if TYPE_CHECKING:",
            id="coveragerc-prefixed",
        ),
        pytest.param(
            ".coveragerc.toml",
            '[report]\nexclude_also = ["if TYPE_CHECKING:"]\n',
            "if TYPE_CHECKING:",
            id="coveragerc-toml",
        ),
        pytest.param(
            ".coveragerc.toml",
            "[tool.coverage.coverage_conditional_plugin.rules]\nlinux-only = \"sys_platform != 'linux'\"\n",
            "def f():  # pragma: linux-only",
            id="coveragerc-toml-prefixed",
        ),
        pytest.param(
            "setup.cfg",
            "[coverage:report]\nexclude_also =\n    def __repr__\n",
            "    def __repr__(self):",
            id="setup-cfg",
        ),
        pytest.param(
            "tox.ini",
            "[coverage:coverage_conditional_plugin]\nrules =\n    \"sys_platform != 'win32'\": win-only\n",
            "    os.startfile(path)  # pragma: win-only",
            id="ini-rule",
        ),
    ],
)
def test_a_line_the_repos_own_coverage_config_excludes_is_a_coverage_exclusion(repo, config, text, line):
    commit(repo, {config: text}, "coverage config")

    assert changed(repo, {"src/app.py": f"{line}\n"}) == [("coverage exclusion", "src/app.py", line.strip())]


def test_a_marker_defined_on_the_branch_counts_but_not_on_its_config_line_or_in_prose(repo):
    changes = changed(
        repo,
        {
            "plugin-dev/pyproject.toml": CONDITIONAL_RULES,
            "docs/agents/notes.md": "Lines marked `# pragma: linux-only` count only on Linux.\n",
            "src/reaper.py": "def reap():  # pragma: linux-only\n",
        },
    )

    assert changes == [
        ("coverage exclusion", "src/reaper.py", "def reap():  # pragma: linux-only"),
        ("lint/test config", "plugin-dev/pyproject.toml", "[tool.coverage.coverage_conditional_plugin.rules] changed"),
    ]


@pytest.mark.parametrize(
    ("config", "text"),
    [
        pytest.param("pyproject.toml", '[tool.coverage.report\nexclude_also = ["if \\\\(x"]\n', id="bad-toml"),
        pytest.param("pyproject.toml", '[tool.coverage.report]\nexclude_also = ["if (x"]\n', id="bad-regex"),
        pytest.param("setup.cfg", "exclude_also = if \\(x\n", id="no-section-header"),
        pytest.param("pyproject.toml", 'tool = "x"\n', id="tool-not-a-table"),
        pytest.param("pyproject.toml", '[tool.coverage.report]\nexclude_also = "if"\n', id="exclude-also-not-a-list"),
        pytest.param(
            "pyproject.toml", "[tool.coverage.coverage_conditional_plugin]\nrules = 3\n", id="rules-not-a-table"
        ),
        pytest.param("pyproject.toml", "[tool.coverage]\nreport = 1\n", id="report-not-a-table"),
    ],
)
def test_a_coverage_config_coverage_cannot_read_excludes_nothing(repo, config, text):
    commit(repo, {config: text}, "config")

    assert changed(repo, {"src/app.py": "if (x):\n"}) == []


def merge_pr(repo, branch: str, files: dict[str, str], subject: str) -> str:
    run_git(repo, "switch", "-q", "-c", branch)
    commit(repo, files, branch)
    run_git(repo, "switch", "-q", "main")
    commit(repo, {f"{branch}.log": "main moved\n"}, f"main beside {branch}")
    run_git(repo, "merge", "-q", "--no-ff", "-m", subject, branch)
    return run_git(repo, "rev-parse", "HEAD")


def test_history_scans_every_merged_pr(repo, capsys):
    gated = merge_pr(
        repo, "one", {"tests/test_app.py": "import sys\nsys.exit(0)\n"}, "Merge pull request #1 from a/one"
    )
    clean = merge_pr(repo, "two", {"tests/conftest.py": "x\n"}, "Merge pull request #2 from a/two")
    merge_pr(repo, "three", {"tests/conftest.py": "y\n"}, "Merge branch 'three'")
    run_git(repo, "switch", "-q", "--orphan", "stray")
    commit(repo, {"stray.txt": "x\n"}, "stray")
    run_git(repo, "switch", "-q", "main")
    run_git(
        repo, "merge", "-q", "--no-ff", "--allow-unrelated-histories", "-m", "Merge pull request #4 from a/s", "stray"
    )
    unrelated = run_git(repo, "rev-parse", "HEAD")

    assert gate_drift.main(["--history", "--repo", str(repo)]) == 1

    report = json.loads(capsys.readouterr().out)
    assert [row["merge"] for row in report] == [unrelated, clean, gated]
    assert "git merge-base failed" in report[0]["error"]
    assert report[1] == {
        "merge": clean,
        "subject": "Merge pull request #2 from a/two",
        "changes": [{"kind": "test fixtures/collection", "path": "tests/conftest.py", "detail": "file changed"}],
    }
    assert report[2]["changes"] == []


def test_history_exits_0_when_no_merged_pr_has_gate_changes(repo, capsys):
    merge_pr(repo, "one", {"src/app.py": "x\n"}, "Merge pull request #1 from a/one")

    assert gate_drift.main(["--history", "--repo", str(repo)]) == 0


def test_history_exits_2_outside_a_git_repo(tmp_path, capsys):
    assert gate_drift.main(["--history", "--repo", str(tmp_path)]) == 2
    assert "git log failed" in capsys.readouterr().err
