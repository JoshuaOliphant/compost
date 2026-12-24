# ABOUTME: Tests what a run records about its instrument (OLI-489): case and scorer digests, agent settings without the
# ABOUTME: plugin path, the model the transcripts report, the plugin's version and commit, and the parts that differ.
import json
import shutil

import pytest
from casetools import instrument
from casetools.capture import capture
from casetools.trial import Session, read_session
from conftest import commit, run_git


@pytest.fixture
def case(case_repo):
    found = capture(case_repo.path, case_repo.merge, "Fix add and give fmt two places.", "issue")
    assert found is not None
    return found


def test_a_digest_tells_apart_lists_that_join_to_the_same_bytes():
    assert instrument.digest("ab", "c") != instrument.digest("a", "bc")
    assert instrument.digest("ab", b"c") == instrument.digest(b"ab", "c")


def test_a_case_digest_follows_what_a_trial_meets(case_repo, case):
    before = instrument.case_digest(case_repo.path, case)
    assert before == instrument.case_digest(case_repo.path, case) and len(before) == 64
    case.request = "Fix add another way."
    edited = instrument.case_digest(case_repo.path, case)
    case.tests = case.tests[:1]
    assert len({before, edited, instrument.case_digest(case_repo.path, case)}) == 3


def test_the_scorer_digest_follows_each_cases_judging_commands(case_repo, case):
    before = instrument.scorer_digest(case_repo.path, [case])
    assert before == instrument.scorer_digest(case_repo.path, [case])
    other = capture(case_repo.path, case_repo.passes_at_start, "x", "pr-description")
    assert other is not None
    both = instrument.scorer_digest(case_repo.path, [case, other])
    assert both == instrument.scorer_digest(case_repo.path, [other, case]) != before


def test_the_scorer_modules_are_the_judge_the_trial_and_every_module_of_the_plugin_they_import():
    names = sorted(module.name for module in instrument.scorer_modules())
    assert names == [
        "at_commit.py",
        "gate_record.py",
        "judge.py",
        "process.py",
        "rules.py",
        "sandbox.py",
        "store.py",
        "trial.py",
    ]


def test_a_module_the_judge_reaches_only_through_another_counts(tmp_path, monkeypatch):
    sources = {
        "judge.py": "from casetools.middle import x\nimport beside, json\n",
        "middle.py": "from casetools import leaf\n",
        "leaf.py": "import json\n",
        "trial.py": "from casetools.judge import Judge\n",
        "unused.py": "",
        "../beside.py": "from other import y\n",
        "../other.py": "",
        "../elsewhere.py": "",
    }
    tools = tmp_path / "casetools"
    tools.mkdir()
    for name, source in sources.items():
        (tools / name).write_text(source)
    monkeypatch.setattr(instrument, "CASETOOLS", tools)
    names = [module.name for module in instrument.scorer_modules()]
    assert sorted(names) == ["beside.py", "judge.py", "leaf.py", "middle.py", "other.py", "trial.py"]


@pytest.mark.parametrize(("module", "counts"), [("process.py", True), ("store.py", True), ("health.py", False)])
def test_oli552_ac6_the_scorer_digest_follows_the_source_of_what_the_judge_imports(
    case_repo, case, tmp_path, monkeypatch, module, counts
):
    package = tmp_path / "casetools"
    shutil.copytree(instrument.CASETOOLS, package, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(instrument, "CASETOOLS", package)
    before = instrument.scorer_digest(case_repo.path, [case])
    with (package / module).open("a") as source:
        source.write("\n# edited\n")
    assert (instrument.scorer_digest(case_repo.path, [case]) != before) is counts


def test_imports_of_casetools_are_read_in_every_form(tmp_path):
    module = tmp_path / "entry.py"
    module.write_text(
        "import json\nimport casetools.alpha\nfrom casetools import beta\nfrom casetools.gamma import x\nfrom . import y\n"
    )
    assert [found.stem for found in instrument.imported(module)] == ["alpha", "beta", "gamma"]


def test_agent_settings_leave_out_the_plugin_path_so_two_checkouts_read_the_same():
    one = instrument.agent_settings(["claude", "-p", "--plugin-dir", "/a/plugin", "--model", "m"], "m", 60.0)
    two = instrument.agent_settings(["claude", "-p", "--plugin-dir", "/b/plugin", "--model", "m"], "m", 60.0)
    assert one == two == {"model": "m", "timeout": 60.0, "command": ["claude", "-p", "--plugin-dir", "--model", "m"]}


def test_the_reported_model_is_the_sessions_own_and_a_run_on_two_models_names_both():
    def session(*lines: str) -> Session:
        return read_session("\n".join(lines) + "\n")

    init = {"type": "system", "subtype": "init", "model": "main-model", "claude_code_version": "2.0.1"}
    helper = {"type": "system", "subtype": "init", "model": "helper-model"}
    first = session("not json", '["a list"]', '{"type": "system"}', json.dumps(init), json.dumps(helper))
    assert instrument.reported([first]) == {"model": "main-model", "claude_code": "2.0.1"}
    second = session(json.dumps({**init, "model": "second-model", "claude_code_version": None}))
    silent = session('{"type": "result"}')
    assert instrument.reported([first, second, silent]) == {"model": "main-model, second-model", "claude_code": "2.0.1"}
    assert instrument.reported([silent]) == instrument.reported([]) == {"model": None, "claude_code": None}


def test_the_plugins_version_and_commit_are_read_from_its_checkout(tmp_path, plugin_checkout):
    plugin = plugin_checkout("1.2.3")
    assert instrument.version_of(plugin) == {"version": "1.2.3", "commit": run_git(plugin, "rev-parse", "HEAD")}
    assert instrument.version_of(None) == instrument.version_of(tmp_path) == {"version": None, "commit": None}
    for text in ("{torn", '["no", "object"]'):
        commit(plugin, {".claude-plugin/plugin.json": text}, "broken")
        assert instrument.version_of(plugin)["version"] is None
    assert instrument.head(None) is None and instrument.head(tmp_path) is None


def test_a_checkout_is_dirty_with_any_uncommitted_file_and_a_plain_directory_never_is(tmp_path, plugin_checkout):
    plugin = plugin_checkout("1.2.3")
    assert not instrument.dirty(plugin) and not instrument.dirty(tmp_path)
    (plugin / "untracked.md").write_text("x\n")
    assert instrument.dirty(plugin)


def test_differences_name_each_part_that_differs_in_the_order_asked():
    old = {"cases": {"a": "1"}, "scorer": "s", "n": 3, "agent": {"model": "m", "timeout": 60.0}, "model": "x"}
    new = {**old, "n": 5, "agent": {"model": "other", "timeout": 60.0}, "model": "y"}
    assert instrument.differences(old, old, instrument.ROW_PARTS) == []
    assert instrument.differences(old, new, instrument.ARM_PARTS) == ["requested model", "n"]
    assert instrument.differences(old, new, instrument.ROW_PARTS) == ["n", "agent settings", "reported model"]
    assert instrument.differences({"n": 3}, new, ("n", "requested model")) == ["n", "requested model"]
