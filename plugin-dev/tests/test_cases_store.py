# ABOUTME: Tests the eval-case store: one directory per project keyed by its normalized origin, outside the repo, and
# ABOUTME: the only reader and writer of case files, which refuses unreadable ones by name instead of guessing.
import json

import pytest
from casetools import store
from conftest import run_git


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://github.com/JoshuaOliphant/compost.git", "github.com/joshuaoliphant/compost"),
        ("git@github.com:JoshuaOliphant/compost.git", "github.com/joshuaoliphant/compost"),
        ("ssh://git@github.com:22/JoshuaOliphant/compost/", "github.com/joshuaoliphant/compost"),
        ("http://proxy@127.0.0.1:4567/git/acme/calc", "127.0.0.1/git/acme/calc"),
    ],
)
def test_the_key_is_the_origin_url_without_scheme_user_port_or_suffix(case_repo, url, key):
    run_git(case_repo.path, "remote", "add", "origin", url)
    assert store.repo_key(case_repo.path) == key


def test_without_a_remote_every_worktree_shares_the_repo_roots_key(case_repo, tmp_path):
    run_git(case_repo.path, "worktree", "add", "-q", "--detach", str(tmp_path / "wt"))
    assert store.repo_key(tmp_path / "wt") == store.repo_key(case_repo.path) == str(case_repo.path.resolve())


def test_store_defaults_under_the_cases_home_until_one_is_recorded(case_repo, cases_home, tmp_path):
    run_git(case_repo.path, "remote", "add", "origin", "https://github.com/acme/calc.git")
    assert store.store_dir(case_repo.path) == cases_home / "github-com-acme-calc"
    assert not store.recorded(case_repo.path)
    store.record_store(case_repo.path, tmp_path / "elsewhere")
    assert store.store_dir(case_repo.path) == (tmp_path / "elsewhere").resolve()
    assert store.recorded(case_repo.path)


def test_a_store_inside_the_repository_is_refused(case_repo, monkeypatch):
    with pytest.raises(store.CaseFileError, match="outside the repository"):
        store.record_store(case_repo.path, case_repo.path / ".cases")
    monkeypatch.setenv("COMPOST_CASES_HOME", str(case_repo.path / "cases"))
    with pytest.raises(store.CaseFileError, match="outside the repository"):
        store.store_dir(case_repo.path)


def test_a_bare_repositorys_worktree_can_keep_its_store_beside_the_bare_repo(case_repo, tmp_path, monkeypatch):
    bare = tmp_path / "proj.git"
    run_git(tmp_path, "clone", "-q", "--bare", str(case_repo.path), str(bare))
    run_git(bare, "worktree", "add", "-q", str(tmp_path / "proj-main"), "main")
    monkeypatch.setenv("COMPOST_CASES_HOME", str(tmp_path / "cases"))
    assert store.store_dir(tmp_path / "proj-main").parent == tmp_path / "cases"


def case(case_id="abc123", **changes):
    return store.Case(
        id=case_id, start="s", fix="f", request="do it", request_source="issue", tests=["t.py"], **changes
    )


def test_cases_round_trip_with_their_history(tmp_path):
    saved = case()
    saved.move("healthy", "health", start_fails="Suite")
    store.save_case(tmp_path, saved)
    (loaded,) = store.load_cases(tmp_path)
    assert loaded == saved
    assert loaded.history[0]["kind"] == "health" and loaded.history[0]["detail"]["state"] == "healthy"
    assert store.load_case(tmp_path, "abc123") == saved
    assert store.load_cases(tmp_path / "empty") == []


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("{not json", "unreadable case"),
        ("[1, 2]", "must hold a JSON object"),
        ('{"id": "x"}', "not a case"),
        (json.dumps({**vars(case()), "state": "lost"}), "unknown state 'lost'"),
    ],
)
def test_an_unreadable_case_file_is_named(tmp_path, text, reason):
    (tmp_path / "cases").mkdir()
    (tmp_path / "cases" / "bad.json").write_text(text)
    with pytest.raises(store.CaseFileError, match=reason) as raised:
        store.load_cases(tmp_path)
    assert raised.value.path == tmp_path / "cases" / "bad.json"


def test_a_missing_case_is_an_error(tmp_path):
    with pytest.raises(store.CaseFileError, match="no case nope"):
        store.load_case(tmp_path, "nope")


@pytest.mark.parametrize(("text", "reason"), [("{oops", "unreadable store index"), ("[]", "must be a JSON object")])
def test_an_unreadable_index_is_named(case_repo, cases_home, text, reason):
    cases_home.mkdir()
    (cases_home / "stores.json").write_text(text)
    with pytest.raises(store.CaseFileError, match=reason):
        store.store_dir(case_repo.path)


def test_an_unwritable_store_raises_with_the_reason(tmp_path):
    (tmp_path / "blocked").write_text("a file where the store's directory should be")
    with pytest.raises(store.CaseFileError, match="can't write"):
        store.save_case(tmp_path / "blocked", case())


def test_the_last_readable_run_and_store_records(tmp_path):
    assert store.last_run(tmp_path) is None
    store.save_run(tmp_path, {"solved_rate": 0.5})
    (tmp_path / "runs" / "zzzz.json").write_text("{torn")
    assert store.last_run(tmp_path) == {"solved_rate": 0.5}
    assert store.load_meta(tmp_path, "backfill") == {}
    store.save_meta(tmp_path, "backfill", {"scanned": 3})
    assert store.load_meta(tmp_path, "backfill") == {"scanned": 3}
    (tmp_path / "backfill.json").write_text("{torn")
    with pytest.raises(store.CaseFileError, match="unreadable"):
        store.load_meta(tmp_path, "backfill")


def test_a_run_never_replaces_another_and_an_incomplete_run_is_not_the_last_run(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "now", lambda: "2026-12-18T07:00:00+00:00")
    paths = [
        store.save_run(tmp_path, results)
        for results in ({"order": 1}, {"order": 2, "incomplete": "interrupted"}, {"order": 3, "incomplete": "budget"})
    ]
    assert len({path.name for path in paths}) == 3
    (tmp_path / "runs" / "zzzz.json").write_text("{torn")
    assert [found["order"] for found in store.runs(tmp_path)] == [3, 2, 1]
    assert store.last_run(tmp_path) == {"order": 1}
    assert store.runs(tmp_path / "no-store") == []


def test_release_rows_append_in_order_and_an_unreadable_history_is_refused(tmp_path):
    assert store.load_history(tmp_path / "fresh") == []
    store.append_history(tmp_path / "fresh", {"row": 1})
    store.append_history(tmp_path / "fresh", {"row": 2})
    assert store.load_history(tmp_path / "fresh") == [{"row": 1}, {"row": 2}]
    (tmp_path / "torn").mkdir()
    (tmp_path / "torn" / "history.jsonl").write_text('{"row": 1}\n{torn\n')
    with pytest.raises(store.CaseFileError, match="unreadable"):
        store.load_history(tmp_path / "torn")
    (tmp_path / "blocked" / "history.jsonl").mkdir(parents=True)
    with pytest.raises(store.CaseFileError, match="can't write"):
        store.append_history(tmp_path / "blocked", {"row": 1})
    with pytest.raises(store.CaseFileError, match="unreadable"):
        store.load_history(tmp_path / "blocked")
