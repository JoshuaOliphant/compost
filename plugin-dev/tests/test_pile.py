# ABOUTME: Tests pile.py: reading pile.toml, and discover's search for skill repos it does not track yet.
# ABOUTME: compostskills tests the upstream drift, pin moves and NOTICE that pile.py used to own.
import json
import os
from datetime import date
from pathlib import Path

import pile
import pytest
from conftest import commit, run_git


def test_load_reads_sources_with_their_feeds(pile_file):
    acme, own, watch = pile.load(pile_file).sources
    assert (acme.role, own.role, watch.role) == ("input", "frozen", "reference")
    assert acme.feeds["skills/to-tickets"] == ["slice", "spec"]
    assert own.feeds == {}


def test_load_reads_the_replaces_table_and_tolerates_its_absence(pile_file):
    assert pile.load(pile_file).replaces == pile.Replaces((), ())
    pile_file.write_text(pile_file.read_text() + '\n[replaces]\nplugins = ["a@b"]\n')
    assert pile.load(pile_file).replaces == pile.Replaces(("a@b",), ())


VALID = '[[source]]\nname = "x"\nrepo = "a/b"\nrole = "input"\nlicense = "MIT"\ncopyright = "(c) X"\npin = "c"\n'
WITHOUT_PIN = VALID.replace('pin = "c"\n', "")
WITH_EXTRA = VALID + 'sha = "d"\n'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (VALID.replace("input", "vendored"), "x: role must be one of input, frozen, reference, not 'vendored'"),
        (WITHOUT_PIN, r"source 1 \(x\): missing pin"),
        (WITH_EXTRA, r"source 1 \(x\): unknown field sha"),
        (
            VALID.replace('copyright = "(c) X"\n', ""),
            "x: needs its copyright line, which NOTICE carries for every input source",
        ),
        (
            VALID.replace('copyright = "(c) X"\n', 'copyright = ""\n'),
            "x: needs its copyright line, which NOTICE carries for every input source",
        ),
        ("[[source]\n", "cannot read .*pile.toml"),
    ],
    ids=["unknown role", "missing field", "unknown field", "no copyright", "empty copyright", "not toml"],
)
def test_load_names_what_is_wrong_with_the_file(tmp_path, text, message):
    path = tmp_path / "pile.toml"
    path.write_text(text)
    with pytest.raises(pile.PileError, match=message):
        pile.load(path)


def test_load_reports_a_missing_file(tmp_path):
    with pytest.raises(pile.PileError, match="cannot read .*absent.toml"):
        pile.load(tmp_path / "absent.toml")


def test_git_missing_from_path_is_reported(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(pile.PileError, match="git not found on PATH"):
        pile.git("--version")


DISCOVER = """
[discover]
queries = ["topic:agent-skills", "topic:claude-skills"]
min_stars = 100
active_days = 30

[[discover.marketplace]]
repo = "market/place"
categories = ["development"]

[discover.declined]
"Nope/Skills" = "a personal setup"
"""


def repo_item(name: str, stars: int, description: str | None = "does things") -> dict:
    return {
        "full_name": name,
        "stargazers_count": stars,
        "pushed_at": "2026-12-01T10:00:00Z",
        "description": description,
    }


def fake_repo(github: Path, repo: str, files: dict[str, str]) -> Path:
    path = github / f"{repo}.git"
    path.mkdir(parents=True)
    run_git(path, "init", "-q", "-b", "main")
    run_git(path, "config", "user.email", "t@example.com")
    run_git(path, "config", "user.name", "Tester")
    commit(path, files, "first")
    return path


def marketplace_json(plugins: list[dict]) -> str:
    return json.dumps({"name": "place", "plugins": plugins})


@pytest.fixture
def discover_pile(pile_file, monkeypatch, tmp_path) -> Path:
    pile_file.write_text(pile_file.read_text() + DISCOVER)
    monkeypatch.setattr(pile, "DISCOVER_CLONES", tmp_path / "discover")
    plugins = [
        {"name": "a", "category": "development", "source": {"source": "url", "url": "https://github.com/Big/Tool.git"}},
        {"name": "b", "category": "development", "source": {"source": "github", "repo": "small/kit"}},
        {
            "name": "c",
            "category": "development",
            "source": {"source": "git-subdir", "url": "https://github.com/small/kit.git"},
        },
        {"name": "d", "category": "database", "source": {"source": "url", "url": "https://github.com/db/thing.git"}},
        {"name": "e", "category": "development", "source": "./plugins/local"},
        {"name": "f", "category": "development", "source": {"source": "url", "url": "https://gitlab.com/x/y.git"}},
    ]
    fake_repo(tmp_path / "github", "market/place", {".claude-plugin/marketplace.json": marketplace_json(plugins)})
    return pile_file


class StubSearch:
    """Answers GitHub searches from a table keyed by the query's first word, and records every query."""

    def __init__(self, answers: dict[str, list[dict]]):
        self.answers = answers
        self.queries: list[str] = []

    def __call__(self, query: str, per_page: int) -> list[dict]:
        self.queries.append(query)
        return self.answers.get(query.split()[0], [])


def ships(skills: int = 0, hooks: bool = False):
    def check(candidate):
        candidate.skills, candidate.hooks = skills.get(candidate.repo, 0) if isinstance(skills, dict) else skills, hooks

    return check


def test_discover_ranks_untracked_repos_and_leaves_out_tracked_and_declined_ones(discover_pile):
    search = StubSearch(
        {
            "topic:agent-skills": [
                repo_item("Else/Skills", 900),
                repo_item("nope/skills", 800),
                repo_item("b/one", 300),
            ],
            "topic:claude-skills": [repo_item("b/one", 300), repo_item("a/two", 300), repo_item("c/big", 5000)],
            "repo:Big/Tool": [repo_item("Big/Tool", 50)],
        }
    )
    found = pile.discover(discover_pile, 10, search, ships({"c/big": 3, "a/two": 1, "Big/Tool": 2}), date(2026, 12, 13))
    shown, skipped = found.shown, found.skipped
    assert [c.repo for c in shown] == ["c/big", "a/two", "Big/Tool"]
    assert [c.repo for c in skipped] == ["b/one"]
    assert skipped[0].found_by == ["topic:agent-skills", "topic:claude-skills"]
    assert shown[2].found_by == ["market/place"]
    assert (found.declined, found.searches, found.unchecked) == (1, 3, 0)
    filters = "fork:false archived:false pushed:>=2026-11-13 stars:>=100"
    assert search.queries == [
        f"topic:agent-skills {filters}",
        f"topic:claude-skills {filters}",
        f"repo:Big/Tool repo:small/kit {filters}",
    ]


def test_discover_checks_trees_only_until_it_has_enough(discover_pile, monkeypatch):
    items = [repo_item(f"o/r{n}", 1000 - n) for n in range(5)]
    checked = []

    def check(candidate):
        checked.append(candidate.repo)
        candidate.skills = 1

    found = pile.discover(discover_pile, 2, StubSearch({"topic:agent-skills": items}), check)
    assert [c.repo for c in found.shown] == checked == ["o/r0", "o/r1"]
    assert found.unchecked == 3
    monkeypatch.setattr(pile, "CHECK_LIMIT", 3)
    found = pile.discover(discover_pile, 5, StubSearch({"topic:agent-skills": items}), ships())
    assert (found.shown, len(found.skipped), found.unchecked) == ([], 3, 2)


def test_discover_batches_marketplace_repos_into_searches(discover_pile, monkeypatch):
    monkeypatch.setattr(pile, "REPOS_PER_SEARCH", 1)
    search = StubSearch({})
    assert pile.discover(discover_pile, 5, search, ships()).searches == 4
    assert [q.split()[0] for q in search.queries][2:] == ["repo:Big/Tool", "repo:small/kit"]


def test_marketplace_repos_reads_every_category_when_none_is_named(discover_pile):
    assert pile.marketplace_repos(pile.Marketplace("market/place")) == ["Big/Tool", "small/kit", "db/thing"]


def test_marketplace_without_a_listing_is_reported(discover_pile, tmp_path):
    fake_repo(tmp_path / "github", "bare/place", {"README.md": "no listing\n"})
    with pytest.raises(pile.PileError, match="cannot read bare/place's .claude-plugin/marketplace.json"):
        pile.marketplace_repos(pile.Marketplace("bare/place"))


def test_tree_check_counts_skills_and_finds_hooks_and_agents(discover_pile, tmp_path):
    fake_repo(
        tmp_path / "github",
        "kit/full",
        {
            "SKILL.md": "root\n",
            "skills/a/SKILL.md": "a\n",
            "skills/b/SKILL.md": "b\n",
            "skills/b/NOT-SKILL.md": "x\n",
            "hooks/hooks.json": "{}\n",
            "agents/reviewer.md": "r\n",
        },
    )
    fake_repo(
        tmp_path / "github",
        "kit/app",
        {"src/hooks/useThing.ts": "x\n", "agents/notes.txt": "x\n", "docs/agents/tracker.md": "x\n"},
    )
    fake_repo(
        tmp_path / "github",
        "kit/nested",
        {
            "plugins/p/.claude-plugin/plugin.json": "{}\n",
            "plugins/p/agents/a.md": "a\n",
            ".claude/hooks/hooks.json": "{}\n",
        },
    )
    full = pile.Candidate("kit/full", 1, "2026-12-01", "", [])
    pile.tree_check(full)
    pile.tree_check(full)
    assert (full.skills, full.hooks, full.agents) == (3, True, True)
    app = pile.Candidate("kit/app", 1, "2026-12-01", "", [])
    pile.tree_check(app)
    assert (app.skills, app.hooks, app.agents) == (0, False, False)
    nested = pile.Candidate("kit/nested", 1, "2026-12-01", "", [])
    pile.tree_check(nested)
    assert (nested.skills, nested.hooks, nested.agents) == (0, True, True)
    gone = pile.Candidate("kit/gone", 1, "2026-12-01", "", [])
    pile.tree_check(gone)
    assert "kit/gone" in gone.unreadable and gone.skills == 0


@pytest.mark.parametrize(
    ("text", "message"),
    [("", "pile.toml has no \\[discover\\] table"), ("[discover\n", "cannot read .*pile.toml")],
    ids=["no table", "not toml"],
)
def test_load_discover_names_what_is_wrong(tmp_path, text, message):
    path = tmp_path / "pile.toml"
    path.write_text(text)
    with pytest.raises(pile.PileError, match=message):
        pile.load_discover(path)


def test_load_discover_defaults(tmp_path):
    path = tmp_path / "pile.toml"
    path.write_text('[discover]\nqueries = ["topic:x"]\n')
    assert pile.load_discover(path) == pile.Discover(("topic:x",), (), {}, 0, 90)


def fake_gh(tmp_path: Path, monkeypatch, body: str) -> Path:
    """A gh on PATH that writes its arguments to a file and then runs `body`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> {tmp_path}/gh-args\n{body}\n')
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return tmp_path / "gh-args"


def test_gh_search_asks_for_the_most_starred_repos(tmp_path, monkeypatch):
    answer = json.dumps({"items": [repo_item("o/r", 5)]})
    args = fake_gh(tmp_path, monkeypatch, f"echo '{answer}'")
    assert pile.gh_search("topic:x stars:>=1", 30) == [repo_item("o/r", 5)]
    assert args.read_text().splitlines() == [
        "api",
        "-X",
        "GET",
        "search/repositories",
        "-f",
        "q=topic:x stars:>=1",
        "-f",
        "sort=stars",
        "-f",
        "per_page=30",
    ]


def test_gh_search_failures_are_reported(tmp_path, monkeypatch):
    fake_gh(tmp_path, monkeypatch, "echo 'API rate limit exceeded' >&2; exit 1")
    with pytest.raises(pile.PileError, match="GitHub search 'q' failed: API rate limit exceeded"):
        pile.gh_search("q", 1)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(pile.PileError, match="gh not found on PATH"):
        pile.gh_search("q", 1)


def test_cli_discover_prints_candidates_and_reports_a_failed_search(discover_pile, tmp_path, monkeypatch, capsys):
    fake_repo(tmp_path / "github", "kit/full", {"skills/a/SKILL.md": "a\n", "hooks/hooks.json": "{}\n"})
    fake_repo(tmp_path / "github", "kit/empty", {"README.md": "x\n"})
    items = [repo_item("kit/full", 700, "Skills\n  for   agents"), repo_item("kit/empty", 600, None)]
    items.append(repo_item("kit/gone", 550))
    items.append(repo_item("nope/skills", 500))
    (tmp_path / "answer.json").write_text(json.dumps({"items": items}))
    fake_gh(tmp_path, monkeypatch, f"cat {tmp_path}/answer.json")
    assert pile.main(["--pile", str(discover_pile), "discover", "--limit", "3"]) == 0
    clone = tmp_path / "discover" / "kit_full"
    assert capsys.readouterr().out == (
        "1 untracked repos ship skills, hooks or agents (3 GitHub searches):\n"
        "  kit/full  ★700  pushed 2026-12-01  1 skills, hooks  via topic:agent-skills, topic:claude-skills, market/place\n"
        "    Skills for agents\n"
        f"    read: git -C {clone} ls-tree -r --name-only HEAD\n"
        "ship no SKILL.md, hooks or agents: kit/empty\n"
        f"could not read kit/gone: fatal: '{tmp_path}/github/kit/gone.git' does not appear to be a git repository\n"
        "left out 1 declined in [discover.declined]\n"
    )
    fake_gh(tmp_path / "bin", monkeypatch, "echo 'Bad credentials' >&2; exit 1")
    assert pile.main(["--pile", str(discover_pile), "discover"]) == 1
    assert "failed: Bad credentials" in capsys.readouterr().err


def test_render_discover_with_nothing_found():
    found = pile.Found([], [], 0, 2, 0)
    assert pile.render_discover(found) == "0 untracked repos ship skills, hooks or agents (2 GitHub searches):"
    found.unchecked = 4
    assert pile.render_discover(found).endswith("\nnot checked, fewer stars: 4 more (raise --limit to see them)")
