# ABOUTME: Tests ready_job.py, the ready check's job, on recorded pull request events against a stand-in for GitHub's API,
# ABOUTME: and the workflow file compost:setup installs: what it may do, and that no word of a pull request reaches a shell.
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import ready_job
import yaml
from conftest import PLUGIN_ROOT
from ready_rule import Proof, Round, Verify, put

REPO = "acme/app"
BASE, HEAD = "a" * 40, "b" * 40
AXES = {"Standards": "completed", "Spec": "completed"}
PROOF = Proof(
    Verify(HEAD, "6/6", "3/3", "ran"),
    (
        Round(
            BASE,
            HEAD,
            1,
            "workflow",
            AXES,
            "ran",
            "https://x/1",
            "2026-12-29T10:00:00+00:00",
            "2026-12-29T10:00:00+00:00",
        ),
    ),
)
TEMPLATE = PLUGIN_ROOT / "skills" / "setup" / "references" / "ready-workflow.yml"
OWN = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "compost-ready.yml"


def pull(**changed) -> dict:
    """The parts of GitHub's pull request object the job reads, shaped as its REST docs give them."""
    return {
        "number": 7,
        "state": "open",
        "draft": False,
        "title": "Add export",
        "body": put("Adds it.\n", PROOF),
        "user": {"login": "sam", "type": "User"},
        "head": {"ref": "export", "sha": HEAD, "repo": {"full_name": REPO}},
        "commits": 1,
    } | changed


class GitHub:
    """GitHub's REST API over real HTTP, holding one pull request and the statuses set on it."""

    def __init__(self, tmp_path: Path):
        self.pull, self.commits, self.statuses, self.asked = pull(), [commit(HEAD, BASE)], [], []
        self.event = tmp_path / "event.json"
        held = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self, code: int, body: object) -> None:
                held.asked.append((self.path, self.headers["Authorization"]))
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                path, _, query = self.path.partition("?")
                if path == f"/repos/{REPO}/pulls/7":
                    return self.answer(200, held.pull)
                assert path == f"/repos/{REPO}/pulls/7/commits"
                page = int(query.split("page=")[-1])
                self.answer(200, held.commits[(page - 1) * 100 : page * 100])

            def do_POST(self):
                sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                held.statuses.append((self.path.removeprefix(f"/repos/{REPO}/statuses/"), sent))
                self.answer(201, sent)

            def log_message(self, *_):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def run(self, event_pull: dict | None = None) -> int:
        self.event.write_text(json.dumps({"action": "edited", "pull_request": event_pull or self.pull}))
        return ready_job.main(
            {
                "GITHUB_EVENT_PATH": str(self.event),
                "GITHUB_REPOSITORY": REPO,
                "GITHUB_API_URL": f"http://127.0.0.1:{self.server.server_port}",
                "GH_TOKEN": "job-token",
            }
        )


def commit(sha: str, *parents: str) -> dict:
    return {"sha": sha, "parents": [{"sha": parent} for parent in parents]}


@pytest.fixture
def github(tmp_path):
    served = GitHub(tmp_path)
    yield served
    served.server.shutdown()
    served.server.server_close()


def test_ac1_a_proven_pull_request_gets_a_passing_status_on_its_latest_commit(github):
    assert github.run() == 0
    assert github.statuses == [
        (
            HEAD,
            {
                "state": "success",
                "context": "compost/ready",
                "description": "proven: verify and review cover bbbbbbb",
            },
        )
    ]
    assert {token for _, token in github.asked} == {"Bearer job-token"}


@pytest.mark.parametrize(("draft", "state"), [(True, "pending"), (False, "failure")])
def test_ac5_a_pull_request_nobody_wrote_a_proof_on_still_gets_a_status(github, draft, state):
    github.pull = pull(draft=draft, body=None)
    assert github.run() == 0
    [(_, sent)] = github.statuses
    assert (sent["state"], sent["description"]) == (state, "no proof from verify or review")


def test_the_job_judges_the_pull_request_as_it_is_now_and_not_as_the_event_saw_it(github):
    assert github.run(pull(body=None, head={"ref": "export", "sha": BASE, "repo": {"full_name": REPO}})) == 0
    [(where, sent)] = github.statuses
    assert (where, sent["state"]) == (HEAD, "success")


@pytest.mark.parametrize(
    "theirs",
    [
        pytest.param({"head": {"ref": "x", "sha": HEAD, "repo": {"full_name": "sam/app"}}}, id="fork"),
        pytest.param({"head": {"ref": "x", "sha": HEAD, "repo": None}}, id="deleted-fork"),
        pytest.param({"user": {"login": "dependabot[bot]", "type": "Bot"}}, id="bot"),
    ],
)
def test_ac16_a_fork_or_a_bot_gets_no_status_and_no_error(github, theirs, capsys):
    github.pull = pull(**theirs)
    assert github.run() == 0
    assert (github.statuses, github.asked) == ([], [])
    assert "No status for this pull request" in capsys.readouterr().out


def test_a_pull_request_whose_author_left_github_still_gets_a_status(github):
    github.pull = pull(user=None)
    assert github.run() == 0
    assert [sent["state"] for _, sent in github.statuses] == ["success"]


def test_a_pull_request_closed_before_the_job_ran_keeps_the_status_it_had(github):
    github.pull = pull(state="closed", body=None)
    assert github.run(pull()) == 0
    assert github.statuses == []


@pytest.mark.parametrize(
    ("listed", "counted", "state"),
    [
        pytest.param(100, 100, "success", id="a-full-page"),
        pytest.param(150, 150, "success", id="a-second-page"),
        pytest.param(100, 300, "failure", id="more-than-github-lists"),
    ],
)
def test_every_commit_is_read_and_a_list_github_cut_short_is_not_taken_as_whole(github, listed, counted, state):
    shas = [f"{n:040x}" for n in range(1, listed)] + [HEAD]
    github.commits = [commit(sha, parent) for parent, sha in zip([BASE, *shas], shas)]
    github.pull = pull(commits=counted)
    assert github.run() == 0
    assert github.statuses[0][1]["state"] == state


HOSTILE = '$(touch pwned) `touch pwned`; touch pwned #" ${{ github.token }}'


def test_ac17_hostile_words_are_read_and_never_run(github, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    github.pull = pull(
        title=HOSTILE,
        body=f"{HOSTILE}\n<!-- compost-proof 1 {HOSTILE} -->",
        head={"ref": HOSTILE, "sha": HEAD, "repo": {"full_name": REPO}},
    )
    assert github.run() == 0
    assert github.statuses[0][1]["description"] == "the proof block can't be read"
    assert [path.name for path in tmp_path.iterdir()] == ["event.json"]
    assert "pwned" not in capsys.readouterr().out


@pytest.fixture(params=[TEMPLATE, OWN], ids=["installed", "composts-own"])
def workflow(request) -> str:
    return request.param.read_text()


def test_ac18_the_job_may_read_pull_requests_and_write_statuses_and_nothing_else(workflow):
    held = yaml.safe_load(workflow)
    assert held["permissions"] == {"pull-requests": "read", "statuses": "write"}
    assert all("permissions" not in job for job in held["jobs"].values())


def test_ac17_no_word_of_the_pull_request_reaches_the_workflows_shell_and_none_of_its_code_is_checked_out(workflow):
    [job] = yaml.safe_load(workflow)["jobs"].values()
    [step] = job["steps"]
    assert "uses" not in step
    assert "${{" not in step["run"]
    assert set(step["env"]) == {"COMPOST", "GH_TOKEN"}


def test_ac3_and_ac4_the_job_runs_whenever_the_commit_the_text_or_the_draft_state_changes(workflow):
    # YAML 1.1 reads the key `on` as true.
    types = yaml.safe_load(workflow)[True]["pull_request"]["types"]
    assert set(types) == {"opened", "reopened", "edited", "synchronize", "ready_for_review", "converted_to_draft"}


def test_ac18_composts_own_copy_is_the_installed_one_pinned_to_one_commit():
    installed = TEMPLATE.read_text()
    pin = yaml.safe_load(OWN.read_text())["jobs"]["ready"]["steps"][0]["env"]["COMPOST"]
    assert len(pin) == 40 and set(pin) <= set("0123456789abcdef")
    assert OWN.read_text() == installed.replace("<commit>", pin)
