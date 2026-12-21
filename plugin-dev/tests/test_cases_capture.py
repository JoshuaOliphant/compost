# ABOUTME: Tests capture (OLI-228): a landed change becomes a `captured` case holding its start, fix, request and the
# ABOUTME: test files it added or changed; a test-less change leaves a note; capture never writes into the project.
import io
import json
import shutil
from pathlib import Path

import evalcases
import pytest
from casetools import store
from casetools import capture as capturing
from casetools.capture import capture
from casetools.rules import TESTING_DOC, Rules
from conftest import hide_objects, run_git


def cli(repo, *args):
    out = io.StringIO()
    code = evalcases.main(["--repo", str(repo), *args], out)
    return code, out.getvalue()


@pytest.fixture
def request_file(tmp_path):
    path = tmp_path / "request.md"
    path.write_text("Make add add, and give fmt two decimal places.\n")
    return path


def test_ac1_a_merge_with_tests_is_captured_with_its_commits_issue_request_and_tests(case_repo):
    merge = case_repo.merge
    case = capture(case_repo.path, merge, " Fix add. ", "issue", "OLI-9", 7, "oli-9-fix-add")
    assert case is not None
    assert (case.id, case.fix, case.start) == (merge[:12], merge, run_git(case_repo.path, "rev-parse", f"{merge}^1"))
    assert (case.issue, case.pr, case.branch, case.request, case.state) == (
        "OLI-9",
        7,
        "oli-9-fix-add",
        "Fix add.",
        "captured",
    )
    assert case.tests == ["tests/support.py", "tests/test_calc.py", "tests/test_fmt.py"]


def test_ac1_the_cli_saves_the_case_outside_the_project_and_keeps_an_existing_one(case_repo, request_file, cases_home):
    args = ("capture", "--fix", case_repo.merge, "--request-file", str(request_file), "--issue", "OLI-9", "--pr", "7")
    code, said = cli(case_repo.path, *args)
    assert code == evalcases.OK and "captured" in said and "3 held-back test files" in said
    (saved,) = store.load_cases(store.store_dir(case_repo.path))
    assert saved.request == "Make add add, and give fmt two decimal places." and saved.pr == 7
    assert cases_home in store.store_dir(case_repo.path).parents
    assert cli(case_repo.path, *args) == (evalcases.OK, f"{saved.id} already captured; left as it is\n")


def test_ac2_a_change_with_no_tests_is_not_a_case_and_says_why(case_repo, request_file):
    assert capture(case_repo.path, case_repo.readme, "x", "issue") is None
    code, said = cli(case_repo.path, "capture", "--fix", case_repo.readme, "--request-file", str(request_file))
    assert code == evalcases.NO_TESTS and "added or changed no test files" in said
    assert store.load_cases(store.store_dir(case_repo.path)) == []


def test_ac3_a_broken_store_is_reported_with_its_reason(case_repo, request_file, cases_home, tmp_path):
    (tmp_path / "blocked").write_text("not a directory")
    store.record_store(case_repo.path, tmp_path / "blocked")
    code, said = cli(case_repo.path, "capture", "--fix", case_repo.merge, "--request-file", str(request_file))
    assert code == evalcases.STORE_ERROR and "can't write" in said
    (tmp_path / "blocked").unlink()
    (tmp_path / "blocked" / "cases").mkdir(parents=True)
    (tmp_path / "blocked" / "cases" / "old.json").write_text("{torn")
    code, said = cli(case_repo.path, "list")
    assert code == evalcases.STORE_ERROR and "old.json" in said and "unreadable case" in said
    (tmp_path / "blocked" / "cases" / f"{case_repo.merge[:12]}.json").write_text("{torn")
    code, said = cli(case_repo.path, "capture", "--fix", case_repo.merge, "--request-file", str(request_file))
    assert code == evalcases.STORE_ERROR and "unreadable case" in said


def test_ac3_an_unknown_fix_commit_is_an_error_not_a_crash(case_repo, request_file):
    code, said = cli(case_repo.path, "capture", "--fix", "f" * 40, "--request-file", str(request_file))
    assert code == evalcases.STORE_ERROR and "rev-parse" in said


def test_ac17_first_capture_records_the_store_and_leaves_the_project_untouched(case_repo, request_file):
    before = (run_git(case_repo.path, "status", "--porcelain", "-uall"), run_git(case_repo.path, "branch", "-a"))
    assert not store.recorded(case_repo.path)
    cli(case_repo.path, "capture", "--fix", case_repo.merge, "--request-file", str(request_file))
    assert store.recorded(case_repo.path)
    assert (
        run_git(case_repo.path, "status", "--porcelain", "-uall"),
        run_git(case_repo.path, "branch", "-a"),
    ) == before


def test_ac17_where_prints_and_records_the_store(case_repo, tmp_path):
    code, said = cli(case_repo.path, "where")
    assert code == evalcases.OK and "default, not yet recorded" in said
    code, said = cli(case_repo.path, "where", "--set")
    assert "(recorded;" in said and store.recorded(case_repo.path)
    code, said = cli(case_repo.path, "where", "--set", str(tmp_path / "mine"))
    assert said.startswith(str((tmp_path / "mine").resolve()))


def test_test_paths_take_the_dirs_testing_md_names_and_test_like_names(case_repo):
    repo = case_repo.path
    doc = "## Test convention\n\nTests live in `e2e-tests/` and `src/specs/`; fixtures in `data/`.\n\n## Gates\n"
    files = {
        "docs/agents/testing.md": doc,
        "e2e-tests/smoke.sh": "x",
        "src/specs/a.rb": "x",
        "data/f.json": "x",
        "lib/x_test.go": "x",
        "web/a.test.ts": "x",
        "pkg/__tests__/b.js": "x",
        "src/main.py": "x",
    }
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "more")
    expected = ["e2e-tests/smoke.sh", "lib/x_test.go", "pkg/__tests__/b.js", "src/specs/a.rb", "web/a.test.ts"]
    assert capturing.test_paths(repo, "HEAD^", "HEAD") == expected


def test_a_case_can_start_where_a_rebase_landing_began(case_repo):
    start = run_git(case_repo.path, "rev-parse", f"{case_repo.passes_at_start}^")
    case = capture(case_repo.path, case_repo.breaks_gate, "x", "pr-description", start=f"{start}^")
    assert case is not None and case.start == run_git(case_repo.path, "rev-parse", f"{start}^")
    assert case.tests == ["tests/test_more.py", "tests/test_mul.py"] and case.request_source == "pr-description"


def test_list_shows_each_case_with_its_source(case_repo, request_file):
    cli(case_repo.path, "capture", "--fix", case_repo.merge, "--request-file", str(request_file), "--issue", "OLI-9")
    args = (
        "--fix",
        case_repo.breaks_gate,
        "--request-file",
        str(request_file),
        "--pr",
        "11",
        "--source",
        "pr-description",
    )
    cli(case_repo.path, "capture", *args)
    code, said = cli(case_repo.path, "list")
    assert code == evalcases.OK
    assert f"{case_repo.merge[:12]}: captured  [OLI-9; 3 held-back files]" in said
    assert f"{case_repo.breaks_gate[:12]}: captured  [PR 11; 1 held-back files]" in said
    assert json.loads(cli(case_repo.path, "funnel")[1])["awaiting_check"] == 2



def gated(command: str) -> str:
    """A testing.md whose one gate runs `command`."""
    return f"## Gates\n\n| Gate | Command | Status |\n|---|---|---|\n| Suite | `{command}` | passing |\n"


def test_oli612_ac1_a_file_at_a_full_sha_is_read_from_git_once(case_repo):
    first = Rules.read(case_repo.path, case_repo.merge)
    (case_repo.path / TESTING_DOC).write_text(gated("the working tree's copy"))
    hide_objects(case_repo.path)
    assert first.gates and Rules.read(case_repo.path, case_repo.merge) == first


@pytest.mark.parametrize("named", ["ref", "short sha", "missing file"])
def test_oli612_ac2_a_ref_a_short_sha_or_a_missing_file_is_read_afresh(case_repo, named):
    commit = {"ref": "HEAD", "short sha": case_repo.merge[:12], "missing file": case_repo.merge}[named]
    if named == "missing file":
        run_git(case_repo.path, "rm", "-q", TESTING_DOC)
        run_git(case_repo.path, "commit", "-q", "-m", "no testing.md")
        commit = run_git(case_repo.path, "rev-parse", "HEAD")
    (case_repo.path / TESTING_DOC).parent.mkdir(parents=True, exist_ok=True)
    (case_repo.path / TESTING_DOC).write_text(gated("first"))
    Rules.read(case_repo.path, commit)
    (case_repo.path / TESTING_DOC).write_text(gated("second"))
    hide_objects(case_repo.path)
    assert Rules.read(case_repo.path, commit) == Rules.parse(None, gated("second"))


def test_oli612_ac2_a_commit_fetched_after_a_failed_read_is_read_from_git(case_repo, tmp_path):
    other = Path(shutil.copytree(case_repo.path, tmp_path / "other", symlinks=True))
    (other / TESTING_DOC).write_text(gated("committed"))
    run_git(other, "add", TESTING_DOC)
    run_git(other, "commit", "-q", "-m", "gates")
    sha = run_git(other, "rev-parse", "HEAD")
    (case_repo.path / TESTING_DOC).write_text(gated("working"))
    assert Rules.read(case_repo.path, sha) == Rules.parse(None, gated("working"))
    run_git(case_repo.path, "fetch", "-q", str(other), "HEAD")
    assert Rules.read(case_repo.path, sha) == Rules.parse(gated("committed"), gated("working"))
