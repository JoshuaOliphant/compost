# ABOUTME: Tests a case's judging rules (OLI-548): testing.md's Gates rows, Setup and Held-back tests lines and test
# ABOUTME: directories, read once at the fix commit with the working tree's copy as the fallback, and which files are tests.
import pytest
from casetools import rules
from casetools.capture import capture
from casetools.rules import Gate, Rules
from conftest import run_git


def gates_of(doc: str) -> list[str]:
    return [gate.command for gate in Rules.parse(doc, None).gates]


def test_ac1_the_rules_are_read_from_testing_md_at_the_fix(case_repo):
    assert Rules.read(case_repo.path, case_repo.merge) == Rules(
        setup=(),
        gates=(Gate("Suite", "python3 -m unittest discover -q -s tests -t ."), Gate("Lint", "test ! -e BROKEN")),
        held_back=None,
        test_dirs=("tests/",),
    )


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("| Suite | `pytest -q \\|\\| exit 1` | passing |", [Gate("Suite", "pytest -q || exit 1")]),
        ("| Types | `ty check` | broken: 3 errors |", []),
        ("| Lint | `ruff check .` |", [Gate("Lint", "ruff check .")]),
        ("```\n| Fake | `rm -rf /` | passing |\n```", []),
    ],
)
def test_gate_rows_keep_escaped_pipes_and_skip_broken_rows_and_fenced_examples(table, expected):
    doc = f"## Gates\n\n| Gate | Command | Status |\n|---|---|---|\n{table}\n\n```\n## Not a heading\n```\n"
    found = Rules.parse(doc + "~~~\nSetup: `make all`\n~~~\n", None)
    assert (list(found.gates), found.setup) == (expected, ())


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        ("````\n```\n| Fake | `x` | passing |\n```\n````\n| Real | `y` | passing |\n", ["y"]),
        ("```x``` is inline code\n| Real | `y` | passing |\n", ["y"]),
        ("~~~\n| Fake | `x` | passing |\n", []),
    ],
)
def test_fences_open_and_close_the_way_commonmark_reads_them(doc, expected):
    assert gates_of(f"## Gates\n\n{doc}") == expected


def test_the_setup_line_names_each_command_in_backticks():
    doc = "## Run\n\n- Setup: `uv sync --group dev`, then `npm ci`.\nSetup: none\n"
    assert Rules.parse(doc, None).setup == ("uv sync --group dev", "npm ci")


def test_the_test_convention_names_test_directories():
    doc = "## Test convention\n\nTests live in `e2e-tests/` and `src/specs/`; fixtures in `data/`.\n\n## Gates\n"
    assert Rules.parse(doc, None).test_dirs == ("e2e-tests/", "src/specs/")


@pytest.mark.parametrize(
    ("at_commit", "working", "expected"),
    [
        pytest.param("## Gates\n| A | `a` |\n", "## Gates\n| B | `b` |\n", ["a"], id="the-commits-doc"),
        pytest.param(None, "## Gates\n| B | `b` |\n", ["b"], id="no-doc-at-the-commit-reads-the-working-trees"),
        pytest.param("# no table\n", "## Gates\n| B | `b` |\n", [], id="a-doc-without-gates-has-none"),
        pytest.param(None, None, [], id="no-doc-anywhere"),
    ],
)
def test_ac2_gates_fall_back_only_when_the_commit_has_no_doc(at_commit, working, expected):
    assert [gate.command for gate in Rules.parse(at_commit, working).gates] == expected


@pytest.mark.parametrize(
    ("at_commit", "working", "expected"),
    [
        pytest.param("Held-back tests: `mine {tests}`\n", "Held-back tests: `today {tests}`\n", "mine {tests}", id="the-commits-line"),
        pytest.param("# no line\n", "- Held-back tests: `uv run pytest --no-cov {tests}`, alone.\n", "uv run pytest --no-cov {tests}", id="the-working-trees-line"),
        pytest.param("Held-back tests: `pytest` has no placeholder\n```\nHeld-back tests: `fake {tests}`\n```\n", None, None, id="no-placeholder-or-fenced"),
    ],
)  # fmt: skip
def test_ac2_the_held_back_command_is_the_commits_line_else_the_working_trees(at_commit, working, expected):
    assert Rules.parse(at_commit, working).held_back == expected


def test_ac2_a_commit_without_testing_md_reads_the_working_trees(case_repo):
    first = run_git(case_repo.path, "rev-list", "--max-parents=0", "HEAD")
    run_git(case_repo.path, "rm", "-q", "--cached", "docs/agents/testing.md")
    assert Rules.read(case_repo.path, "f" * 40) == Rules.read(case_repo.path, first)
    (case_repo.path / "docs/agents/testing.md").unlink()
    assert Rules.read(case_repo.path, "f" * 40) == Rules((), (), None, ())


def test_the_fingerprint_is_setup_gates_held_back_command_and_test_directories():
    found = Rules(("npm ci",), (Gate("Suite", "pytest"),), "pytest {tests}", ("tests/",))
    assert found.fingerprint == [["npm ci"], [["Suite", "pytest"]], "pytest {tests}", ["tests/"]]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("e2e-tests/smoke.sh", True),
        ("lib/x_test.go", True),
        ("web/a.test.ts", True),
        ("pkg/__tests__/b.js", True),
        ("conftest.py", True),
        ("pkg/conftest.py", True),
        ("data/f.json", False),
        ("src/main.py", False),
    ],
)
def test_a_test_is_under_a_named_or_test_directory_or_named_like_one(path, expected):
    assert Rules((), (), None, ("e2e-tests/",)).is_test(path) is expected


def test_held_back_files_not_named_like_tests_are_support(case_repo):
    case = capture(case_repo.path, case_repo.merge, "Fix it.", "issue")
    assert case is not None
    case.tests = ["tests/support.py", "tests/test_calc.py", "tests/test_fmt.py"]
    assert rules.test_modules(case) == ["tests/test_calc.py", "tests/test_fmt.py"]
    case.tests = ["tests/support.py"]
    assert rules.test_modules(case) == ["tests/support.py"]
