# ABOUTME: Tests ready_setup.py, compost:setup's offer of the ready check: what it reports, its estimate of Actions minutes,
# ABOUTME: and that an answer changes only the workflow, one entry in the instructions file and one line in testing.md.
import json
from datetime import UTC, datetime

import gate_record
import pytest
import ready_setup
import yaml
from conftest import run_git
from tracker import TrackerError, run_command

NOW = datetime(2026, 12, 29, tzinfo=UTC)
NEW, OLD = "a" * 40, "b" * 40
AGENTS = "# App\n\n## Agent skills\n\n### Docs\n\nIn the core docs.\n\n## Style\n\nShort.\n"
TESTING = "# Tests\n\n## Gates\n\n| Gate | Command | Status |\n|---|---|---|\n| Suite | `true` | passing |\n"


class Repo:
    """A checkout whose origin is on GitHub. Git runs for real, except for asking GitHub; `gh` answers from `github`."""

    def __init__(self, path):
        self.path = path
        self.newest = f"{NEW}\trefs/heads/main\n"
        self.github = {"repos/acme/app": {"private": False}}

    def run(self, args: list[str]) -> str:
        if args[:2] == ["git", "ls-remote"]:
            assert args[2:] == ["https://github.com/JoshuaOliphant/compost", "refs/heads/main"]
            return self.newest
        if args[:2] == ["gh", "api"]:
            return json.dumps(self.github[args[2]])
        return run_command(args)

    def cli(self, *argv: str) -> int:
        return ready_setup.main(list(argv), run=self.run, now=NOW)

    def text(self, name: str) -> str:
        return (self.path / name).read_text()

    def files(self) -> dict[str, str]:
        tracked = [path for path in self.path.rglob("*") if path.is_file() and ".git" not in path.parts]
        return {str(path.relative_to(self.path)): path.read_text() for path in tracked}


@pytest.fixture
def repo(work_repo, monkeypatch) -> Repo:
    monkeypatch.chdir(work_repo)
    run_git(work_repo, "remote", "add", "origin", "git@github.com:acme/app.git")
    (work_repo / "docs" / "agents").mkdir(parents=True)
    (work_repo / gate_record.TESTING_DOC).write_text(TESTING)
    (work_repo / "AGENTS.md").write_text(AGENTS)
    return Repo(work_repo)


def test_ac20_the_offer_says_what_it_adds_that_it_blocks_nothing_and_changes_nothing(repo, capsys):
    before = repo.files()
    assert repo.cli("report") == 0
    assert capsys.readouterr().out == (
        "Ready check: off. It would add .github/workflows/compost-ready.yml and one line to the instructions file. Each "
        "pull request then shows a `compost/ready` status: whether compost's verify and review covered its latest "
        "commit. It blocks nothing. The repo is public, so it costs no Actions minutes.\n"
    )
    assert repo.files() == before


LISTED = "repos/acme/app/pulls?state=all&sort=created&direction=desc&per_page=100"


@pytest.mark.parametrize(
    ("opened", "said"),
    [
        pytest.param(
            ["2026-12-20", "2026-11-30", "2026-11-28"], "about 16 a month, going by the 2 pull", id="recent-ones"
        ),
        pytest.param([], "about 0 a month, going by the 0 pull", id="none"),
        pytest.param(["2026-12-20"] * 100, "at least about 800 a month, going by the 100 pull", id="a-full-list"),
    ],
)
def test_ac20_a_private_repo_hears_about_how_many_actions_minutes_it_would_use(repo, capsys, opened, said):
    repo.github = {
        "repos/acme/app": {"private": True},
        LISTED: [{"number": n, "created_at": f"{day}T10:00:00Z"} for n, day in enumerate(opened)],
        **{f"repos/acme/app/pulls/{n}": {"commits": 5} for n in range(len(opened))},
    }
    assert repo.cli("report") == 0
    assert f"The repo is private, so it uses Actions minutes: {said}" in capsys.readouterr().out


def test_a_repo_that_is_not_on_github_is_not_offered_the_check(repo, capsys):
    run_git(repo.path, "remote", "set-url", "origin", "git@gitlab.com:acme/app.git")
    repo.cli("report")
    run_git(repo.path, "remote", "remove", "origin")
    repo.cli("report")
    assert capsys.readouterr().out == "Ready check: not offered. It needs a repo on GitHub.\n" * 2


def test_ac20_and_ac14_a_yes_adds_the_pinned_job_one_entry_and_the_answer(repo, capsys):
    before = repo.files()
    assert repo.cli("answer", "yes") == 0
    assert (
        "running compost at aaaaaaa. Commit .github/workflows/compost-ready.yml, AGENTS.md and "
        "docs/agents/testing.md." in capsys.readouterr().out
    )
    after = repo.files()
    job = yaml.safe_load(after.pop(".github/workflows/compost-ready.yml"))["jobs"]["ready"]
    assert job["steps"][0]["env"]["COMPOST"] == NEW
    entry = (
        "\n### Ready check\n\nA pull request is ready only when its `compost/ready` status passes, and `compost:finish` "
        "gets it there. A session without compost leaves the pull request a draft and says what is missing: verify, "
        "review, or both.\n"
    )
    assert after == before | {
        "AGENTS.md": AGENTS.replace("In the core docs.\n", f"In the core docs.\n{entry}"),
        gate_record.TESTING_DOC: f"{TESTING}\n## Limits\n\nReady check: on\n",
    }


def test_the_entry_goes_last_when_the_block_ends_the_file(repo):
    (repo.path / "AGENTS.md").unlink()
    (repo.path / "CLAUDE.md").write_text("# App\n\n## Agent skills\n\n### Docs\n\nIn the core docs.\n")
    repo.cli("answer", "yes")
    assert repo.text("CLAUDE.md").endswith("In the core docs.\n" + ready_setup.ENTRY)


FENCED = "```bash\n## Agent skills\n## start it\n```\n"


def test_a_heading_shown_in_a_code_fence_is_not_taken_for_the_block(repo):
    before, after = f"# App\n\n{FENCED}\n## Agent skills\n\n{FENCED}", "\n## Tests\n\nRun them.\n"
    (repo.path / "AGENTS.md").write_text(before + after)
    repo.cli("answer", "yes")
    assert repo.text("AGENTS.md") == before + ready_setup.ENTRY + after


def test_origin_is_the_remote_of_that_name(repo, capsys):
    run_git(repo.path, "remote", "add", "backup-origin", "git@github.com:other/mirror.git")
    assert repo.cli("report") == 0
    assert "The repo is public" in capsys.readouterr().out


def test_ac18_a_second_yes_moves_the_job_to_the_newest_commit_and_adds_nothing_twice(repo, capsys):
    repo.newest = f"{OLD}\trefs/heads/main\n"
    repo.cli("answer", "yes")
    before = repo.files()
    capsys.readouterr()
    assert repo.cli("report") == 0
    repo.newest = f"{NEW}\trefs/heads/main\n"
    repo.cli("report")
    assert capsys.readouterr().out.splitlines() == [
        "Ready check: on, settled. It runs compost at bbbbbbb, the newest.",
        "Ready check: on, settled. It runs compost at bbbbbbb; `answer yes` puts it at aaaaaaa.",
    ]
    repo.cli("answer", "yes")
    workflow = str(ready_setup.WORKFLOW)
    assert repo.files() == before | {workflow: before[workflow].replace(OLD, NEW)}


def test_a_check_that_is_on_with_its_job_gone_says_so(repo, capsys):
    repo.cli("answer", "yes")
    (repo.path / ready_setup.WORKFLOW).unlink()
    capsys.readouterr()
    repo.cli("report")
    assert "compost-ready.yml is gone or names no commit; `answer yes` puts it at aaaaaaa." in capsys.readouterr().out


def test_ac20_a_no_is_recorded_and_not_offered_again(repo, capsys):
    before = repo.files()
    assert repo.cli("answer", "no") == 0
    assert repo.files() == before | {gate_record.TESTING_DOC: f"{TESTING}\n## Limits\n\nReady check: declined\n"}
    capsys.readouterr()
    repo.cli("report")
    assert capsys.readouterr().out == "Ready check: declined, settled.\n"


def test_a_no_after_a_yes_takes_the_job_and_the_entry_out_again(repo):
    before = repo.files()
    repo.cli("answer", "yes")
    repo.cli("answer", "no")
    assert repo.files() == before | {gate_record.TESTING_DOC: f"{TESTING}\n## Limits\n\nReady check: declined\n"}


def test_oli770_ac2_a_no_takes_the_job_and_the_entry_out_when_testing_md_never_said_on(repo):
    before = repo.files()
    repo.cli("answer", "yes")
    (repo.path / gate_record.TESTING_DOC).write_text(TESTING)
    assert repo.cli("answer", "no") == 0
    assert repo.files() == before | {gate_record.TESTING_DOC: f"{TESTING}\n## Limits\n\nReady check: declined\n"}


def test_oli770_a_no_leaves_a_workflow_of_that_name_that_compost_did_not_write(repo):
    hand_written = "name: mine\non: push\n"
    (repo.path / ready_setup.WORKFLOW).parent.mkdir(parents=True)
    (repo.path / ready_setup.WORKFLOW).write_text(hand_written)
    assert repo.cli("answer", "no") == 0
    assert repo.text(str(ready_setup.WORKFLOW)) == hand_written


@pytest.mark.parametrize("missing", ["the-block", "the-newest-commit"])
def test_a_yes_that_cannot_be_carried_out_whole_changes_nothing(repo, capsys, missing):
    if missing == "the-block":
        (repo.path / "AGENTS.md").write_text("# App\n")
    else:
        repo.newest = ""
    before = repo.files()
    assert repo.cli("answer", "yes") == 2
    assert ("Agent skills" if missing == "the-block" else "newest commit") in capsys.readouterr().err
    assert repo.files() == before


def test_a_github_that_does_not_answer_is_an_error(repo, capsys):
    def refuse(args):
        if args[0] == "gh":
            raise TrackerError("gh api failed: not signed in")
        return repo.run(args)

    assert ready_setup.main(["report"], run=refuse, now=NOW) == 2
    assert "not signed in" in capsys.readouterr().err
