# ABOUTME: Tests `skill_drift.py`: grouping skill-drift hits into cross-session patterns on active skills, routing each
# ABOUTME: to its owner, splitting by skill version, /drift's summary, and recording reviews, on a throwaway ~/.claude.
import importlib
import json
import sys

import pytest
import skill_drift
from conftest import skill_drift_hit


def hit(**fields) -> dict:
    return {
        "skill": "compost:implement",
        "kind": "deviated",
        "p": 0.9,
        "at": 1000,
        "session": "s1",
        "turn": "t1",
        "skill_hash": "v1",
        "prompt": "build issue #12",
        "evidence": "USER: build issue #12\nTOOL Write tests/test_new_suite.py",
        **fields,
    }


@pytest.fixture
def machine(claude_home, tmp_path):
    """A ~/.claude with compost and plugin-dev enabled, one personal skill, one skill off, and a marketplace repo."""
    claude_dir = claude_home.dir
    claude_home.install(
        {"id": "compost@oliphant", "scope": "user", "enabled": True},
        {"id": "plugin-dev@official", "scope": "project", "enabled": True},
        {"id": "stick-shift@oliphant", "scope": "user", "enabled": False},
    )
    (claude_dir / "skills" / "grilling").mkdir(parents=True)
    (claude_dir / "skills" / "grilling" / "SKILL.md").write_text("---\nname: grilling\n---\n")
    (claude_dir / "settings.json").write_text(json.dumps({"skillOverrides": {"compost:pause": "off"}}))
    (claude_dir / "projects" / "-repo").mkdir(parents=True)
    (claude_dir / "projects" / "-repo" / "s1.jsonl").write_text("{}\n")
    repo = tmp_path / "repo"
    (repo / "plugins" / "compost" / "skills" / "implement").mkdir(parents=True)
    (repo / "plugins" / "compost" / "skills" / "implement" / "SKILL.md").write_text("---\nname: implement\n---\n")
    (repo / "plugins" / "compost" / ".claude-plugin").mkdir()
    (repo / "plugins" / "compost" / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "compost"}))

    def log(*hits: dict, name: str = "2026-09-29-s.jsonl") -> None:
        path = claude_dir / "skill-drift" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(json.dumps(entry) + "\n" for entry in hits))

    return claude_dir, repo, log


def found(machine, **kwargs) -> dict:
    claude_dir, repo, _ = machine
    return skill_drift.patterns(claude_dir, repo, **kwargs)


@pytest.mark.parametrize(
    ("hits", "expected"),
    [
        ([hit(session="s1"), hit(session="s2", turn="t9")], [("compost:implement", "deviated", 2)]),
        ([hit(session="s1"), hit(session="s1", turn="t2")], []),
        ([hit(session="s1"), hit(session="s2", kind="missing_guidance")], []),
    ],
    ids=["two-sessions-make-a-pattern", "one-session-repeating-is-not", "kinds-are-not-pooled"],
)
def test_a_pattern_needs_the_same_kind_in_two_sessions(machine, hits, expected):
    machine[2](*hits)
    assert [(p["skill"], p["kind"], p["sessions"]) for p in found(machine)["patterns"]] == expected


def test_min_sessions_is_adjustable_and_a_missing_log_is_empty(machine):
    claude_dir, repo, log = machine
    assert skill_drift.patterns(claude_dir, repo) == {"patterns": [], "retired": {}, "unreadable": 0}
    assert skill_drift.summary(claude_dir) == "skill-drift: no drift recorded yet"
    log(hit())
    assert [p["sessions"] for p in found(machine, min_sessions=1)["patterns"]] == [1]


@pytest.mark.parametrize(
    "skill",
    ["stick-shift:ship", "compost:pause", "grill-me", "never-installed:thing"],
    ids=["plugin-disabled", "skill-override-off", "personal-skill-removed", "plugin-not-installed"],
)
def test_hits_on_retired_skills_are_counted_and_left_out(machine, skill):
    machine[2](hit(skill=skill, session="s1"), hit(skill=skill, session="s2"))
    assert found(machine) == {"patterns": [], "retired": {skill: 2}, "unreadable": 0}
    assert (
        skill_drift.summary(machine[0]) == "skill-drift: no open drift\nskill-drift: 2 hits on retired skills left out"
    )


def test_summary_lists_the_open_hits_patterns_counts(machine):
    """/drift's summary leaves out what `patterns` leaves out: reviewed hits, retired skills, earlier skill versions."""
    claude_dir, _, log = machine
    log(
        hit(session="s0", skill_hash="v0", at=1),
        hit(session="s1"),
        hit(session="s2", at=1500, p=0.8, prompt="build issue #13"),
        hit(session="s3", at=2000, prompt="build issue #14"),
        hit(skill="grilling", kind="missing_guidance", session="s1", p=0.61, prompt="grill me on the plan"),
        hit(skill="plugin-dev:hook-development", session="s5", turn="t1", prompt="write a hook"),
        hit(skill="plugin-dev:hook-development", session="s5", turn="t2", at=900, prompt="write a hook"),
        hit(skill="plugin-dev:hook-development", session="s6", kind="corrected", at=800, prompt="no, async"),
        hit(skill="stick-shift:ship", session="s4"),
    )
    skill_drift.mark(claude_dir, ["s3:t1:compost:implement:deviated"])
    assert skill_drift.summary(claude_dir) == (
        "plugin-dev:hook-development  corrected×1 session  deviated×1 session\n"
        '  latest: deviated p=0.90 on "write a hook"\n'
        "compost:implement  deviated×2 sessions (pattern)\n"
        '  latest: deviated p=0.80 on "build issue #13"\n'
        "grilling  missing_guidance×1 session\n"
        '  latest: missing_guidance p=0.61 on "grill me on the plan"\n'
        "skill-drift: 1 hits on retired skills left out"
    )
    assert [(p["skill"], p["sessions"]) for p in found(machine, min_sessions=1)["patterns"]] == [
        ("compost:implement", 2),
        ("grilling", 1),
        ("plugin-dev:hook-development", 1),
        ("plugin-dev:hook-development", 1),
    ]


def test_a_hit_the_mod_writes_reads_back_whole(machine):
    """The contract between hooks/skill-drift.ts, which writes hits, and read_log: tests/skill-drift.test.ts asserts the
    mod writes exactly this hit, so a field either side adds or renames fails one of the two suites."""
    claude_dir, _, log = machine
    written = skill_drift_hit()
    log(written)
    read = skill_drift.read_log(claude_dir)
    assert (read.hits, read.unreadable) == ([skill_drift.Hit(**written)], 0)
    assert read.hits[0].evidence.startswith("USER: run the verify gates")


@pytest.mark.parametrize(
    ("skill", "owner", "file"),
    [
        ("compost:implement", "repo", "plugins/compost/skills/implement/SKILL.md"),
        ("grilling", "personal", "skills/grilling/SKILL.md"),
        ("plugin-dev:hook-development", "third-party", None),
    ],
    ids=["marketplace-plugin", "personal-skill", "someone-elses-plugin"],
)
def test_each_pattern_names_the_skills_owner_and_file(machine, skill, owner, file):
    claude_dir, _, log = machine
    log(hit(skill=skill, session="s1"), hit(skill=skill, session="s2"))
    (pattern,) = found(machine)["patterns"]
    expected = str((claude_dir / file).resolve()) if owner == "personal" else file
    assert (pattern["owner"], pattern["file"]) == (owner, expected)


@pytest.mark.parametrize(
    ("skill", "expected"),
    [("compost:implement", ("repo", "plugin/skills/implement/SKILL.md")), ("other:implement", ("third-party", None))],
    ids=["its-own-plugin", "same-skill-name-in-another-plugin"],
)
def test_a_one_plugin_repo_owns_only_its_own_plugins_skills(tmp_path, skill, expected):
    (tmp_path / "plugin" / "skills" / "implement").mkdir(parents=True)
    (tmp_path / "plugin" / "skills" / "implement" / "SKILL.md").write_text("---\nname: implement\n---\n")
    (tmp_path / "plugin" / ".claude-plugin").mkdir()
    (tmp_path / "plugin" / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "compost"}))
    assert skill_drift.owner(skill, tmp_path / "home", tmp_path) == expected


GONE = {"skill": "compost:build", "prompt": "build issue #12"}


@pytest.fixture
def without_build(machine, claude_home, tmp_path):
    """The machine after compost dropped its build skill: the install ships implement and no build."""
    installed = tmp_path / "cache" / "compost"
    (installed / "skills" / "implement").mkdir(parents=True)
    (installed / "skills" / "implement" / "SKILL.md").write_text("---\nname: implement\n---\n")
    claude_home.install({"id": "compost@oliphant", "scope": "user", "enabled": True, "installPath": str(installed)})
    return machine


def test_ac29_a_hit_on_a_skill_its_plugin_dropped_is_listed_as_gone(without_build, tmp_path):
    claude_dir, _, log = without_build
    log(hit(**GONE, session="s1"), hit(**GONE, session="s2"), hit(session="s1"), hit(session="s2"))
    elsewhere = tmp_path / "elsewhere"  # no checkout of the plugin here, so only the install can tell
    assert [(p["skill"], p["owner"], p["file"]) for p in skill_drift.patterns(claude_dir, elsewhere)["patterns"]] == [
        ("compost:build", "gone", None),
        ("compost:implement", "third-party", None),
    ]
    assert [line for line in skill_drift.summary(claude_dir).splitlines() if "×" in line] == [
        "compost:build (no longer in the installed plugin)  deviated×2 sessions (pattern)",
        "compost:implement  deviated×2 sessions (pattern)",
    ]


@pytest.mark.parametrize(
    ("checkout", "installs", "owner"),
    [
        ("0.9.2", ["0.10.0"], "third-party"),
        ("0.10.0", ["0.10.0"], "third-party"),
        ("0.10", ["0.10.0"], "third-party"),
        ("0.11.0", ["0.10.0"], "gone"),
        ("0.11.0", ["3f2a9c1d0b7e"], "third-party"),
        (None, ["0.10.0"], "third-party"),
        ("0.11.0", ["0.10.0", "3f2a9c1d0b7e"], "third-party"),
        ("0.11.0", ["0.12.0 unread"], "third-party"),
        ("0.11.0", ["0.12.0 nowhere"], "third-party"),
        ("0.10.0", ["0.10"], "third-party"),
    ],
    ids=[
        "the checkout is older",
        "the same version",
        "the same version, written shorter",
        "the checkout is newer",
        "the install goes by a commit",
        "the checkout has no version",
        "one of two installs goes by a commit",
        "a newer install that can't be read",
        "a newer install with no path on record",
        "the same version, installed from a shorter one",
    ],
)
def test_ac29_a_skill_the_install_ships_is_gone_only_when_the_checkout_is_newer(
    without_build, claude_home, tmp_path, checkout, installs, owner
):
    _, repo, log = without_build
    plugin = tmp_path / "cache" / "compost"
    (plugin / "skills" / "new").mkdir()
    (plugin / "skills" / "new" / "SKILL.md").write_text("---\nname: new\n---\n")
    claude_home.install(
        *(
            {
                "id": f"compost@m{n}",
                "enabled": True,
                "installPath": {"unread": str(tmp_path / "missing"), "nowhere": ""}.get(version[7:], str(plugin)),
                "version": version.split()[0],
            }
            for n, version in enumerate(installs)
        )
    )
    (repo / "plugins" / "compost" / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "compost", "version": checkout})
    )
    log(hit(skill="compost:new", session="s1"), hit(skill="compost:new", session="s2"))
    (pattern,) = found(without_build)["patterns"]
    assert (pattern["owner"], pattern["file"]) == (owner, None)


@pytest.mark.parametrize(
    "page",
    ["skills/new/SKILL.md", "skills/brand-new/SKILL.md", "commands/new.md"],
    ids=["its own folder", "a folder of another name", "a command"],
)
def test_a_skill_the_checkout_has_and_the_install_does_not_yet_is_the_repos_to_fix(without_build, page):
    _, repo, log = without_build
    (repo / "plugins" / "compost" / page).parent.mkdir(parents=True, exist_ok=True)
    (repo / "plugins" / "compost" / page).write_text("---\nname: new\n---\n")
    log(hit(skill="compost:new", session="s1"), hit(skill="compost:new", session="s2"))
    (pattern,) = found(without_build)["patterns"]
    assert (pattern["owner"], pattern["file"]) == ("repo", f"plugins/compost/{page}")


@pytest.mark.parametrize(
    ("page", "expected"),
    [("skills/review/SKILL.md", ("repo", "plugin/skills/review/SKILL.md")), ("docs/review.md", ("third-party", None))],
    ids=["its skill", "another page of that name"],
)
def test_a_repo_with_no_plugin_manifest_owns_only_a_skills_own_page(tmp_path, page, expected):
    (tmp_path / "plugin" / page).parent.mkdir(parents=True)
    (tmp_path / "plugin" / page).write_text("")
    assert skill_drift.owner("compost:review", tmp_path / ".claude", tmp_path) == expected


def test_only_the_latest_skill_version_counts_and_earlier_hits_are_reported(machine):
    machine[2](
        hit(session="s1", skill_hash="v1", at=1),
        hit(session="s2", skill_hash="v1", at=2),
        hit(session="s3", skill_hash="v1", at=3),
        hit(session="s4", skill_hash="v2", at=4, kind="missing_guidance"),
        hit(session="s5", skill_hash="v2", at=5),
        hit(session="s6", skill_hash="v2", at=6),
    )
    (pattern,) = found(machine)["patterns"]
    assert (pattern["sessions"], pattern["earlier_versions"]) == (2, 3)
    assert {h["session"] for h in pattern["hits"]} == {"s5", "s6"}


def test_marked_hits_leave_later_runs(machine):
    claude_dir, _, log = machine
    log(hit(session="s1"), hit(session="s2"), hit(session="s3"))
    assert skill_drift.mark(claude_dir, ["s1:t1:compost:implement:deviated"]) == 1
    assert found(machine)["patterns"][0]["sessions"] == 2
    skill_drift.mark(claude_dir, ["s2:t1:compost:implement:deviated", "s1:t1:compost:implement:deviated"])
    assert found(machine)["patterns"] == []
    reviewed = claude_dir / "skill-drift" / "reviewed.json"
    assert json.loads(reviewed.read_text()) == [
        "s1:t1:compost:implement:deviated",
        "s2:t1:compost:implement:deviated",
    ]
    assert reviewed.stat().st_mode & 0o777 == 0o644


def test_hits_carry_their_id_evidence_and_transcript(machine):
    machine[2](hit(session="s1"), hit(session="s2"))
    claude_dir = machine[0]
    hits = found(machine)["patterns"][0]["hits"]
    assert [(h["id"], h["transcript"]) for h in hits] == [
        ("s1:t1:compost:implement:deviated", str(claude_dir / "projects" / "-repo" / "s1.jsonl")),
        ("s2:t1:compost:implement:deviated", None),
    ]
    assert hits[0]["evidence"].startswith("USER: build issue #12")


@pytest.mark.parametrize(
    "bad",
    [{"skill": "x"}, hit(p="0.9"), hit(prompt=None), hit(at="x"), hit(at=True), [hit()]],
    ids=["missing-fields", "p-a-string", "prompt-null", "at-a-string", "at-a-bool", "not-an-object"],
)
def test_unreadable_lines_are_counted_not_dropped_silently(machine, bad):
    claude_dir, _, log = machine
    log(hit(session="s1"), hit(session="s2"))
    with (claude_dir / "skill-drift" / "2026-09-29-s.jsonl").open("a") as handle:
        handle.write("not json\n\n" + json.dumps(bad) + "\n")
    report = found(machine)
    assert (len(report["patterns"]), report["unreadable"]) == (1, 2)
    assert skill_drift.summary(claude_dir).splitlines()[::2] == [
        "compost:implement  deviated×2 sessions (pattern)",
        "skill-drift: 2 unreadable log lines left out",
    ]


def test_cli_prints_patterns_and_marks_reviews(machine, capsys, monkeypatch):
    claude_dir, repo, log = machine
    log(hit(session="s1"), hit(session="s2"))
    monkeypatch.chdir(repo)
    assert skill_drift.main(["--claude-dir", str(claude_dir), "patterns"]) == 0
    assert json.loads(capsys.readouterr().out)["patterns"][0]["file"] == "plugins/compost/skills/implement/SKILL.md"
    assert skill_drift.main(["--claude-dir", str(claude_dir), "summary"]) == 0
    assert capsys.readouterr().out.startswith("compost:implement  deviated×2 sessions (pattern)\n")
    assert skill_drift.main(["--claude-dir", str(claude_dir), "mark", "s1:t1:compost:implement:deviated"]) == 0
    assert capsys.readouterr().out == "1 hits reviewed in all\n"


def test_cli_reports_unreadable_settings(machine, capsys):
    claude_dir, repo, _ = machine
    (claude_dir / "settings.json").write_text("{")
    assert skill_drift.main(["--claude-dir", str(claude_dir), "patterns", "--repo", str(repo)]) == 1
    assert "is not valid JSON" in capsys.readouterr().err


def test_skill_drift_runs_without_pile(machine, monkeypatch):
    monkeypatch.setitem(sys.modules, "pile", None)
    monkeypatch.delitem(sys.modules, "skill_drift")
    fresh = importlib.import_module("skill_drift")
    claude_dir, repo, log = machine
    log(hit(session="s1"), hit(session="s2"))
    assert [p["skill"] for p in fresh.patterns(claude_dir, repo)["patterns"]] == ["compost:implement"]


def test_personal_skill_hits_need_no_claude_cli(machine, monkeypatch):
    claude_dir, repo, log = machine
    log(hit(skill="grilling", session="s1"), hit(skill="grilling", session="s2"))
    monkeypatch.setenv("PATH", "")
    assert [p["skill"] for p in skill_drift.patterns(claude_dir, repo)["patterns"]] == ["grilling"]
