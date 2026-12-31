# ABOUTME: Tests ready_count.py on recorded GitHub answers: which merged pull requests count, what it reads from each, and
# ABOUTME: when the ready check is kept, removed, or judged a month later.
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ready_count
from ready_rule import Finding, Proof, Round, Verify, put

REPO = "acme/app"
BASE, HEAD = "a" * 40, "b" * 40
AXES = {"Standards": "completed", "Spec": "completed"}


def body(*findings: tuple[str, str], rounds=1) -> str:
    held = tuple(
        Finding(str(n), severity, outcome, (HEAD,))
        for n, (severity, outcome) in enumerate(findings)
    )
    made = tuple(
        Round(
            BASE,
            HEAD,
            n,
            "workflow",
            AXES,
            "ran",
            "https://x/1",
            *[f"2027-01-0{n}T10:00:00+00:00"] * 2,
            found,
        )
        for n, found in enumerate([held, *[()] * (rounds - 1)], 1)
    )
    return put("", Proof(Verify(HEAD, "1/1", "1/1", "ran"), made))


class GitHub:
    def __init__(self):
        self.pulls, self.statuses, self.comments, self.pushed = [], {}, {}, {}

    def merge(
        self, state="success", text: str | None = "", at="2027-01-10T10:00:00Z", **changed
    ) -> dict:
        number = len(self.pulls) + 1
        pull = {
            "number": number,
            "merged_at": at,
            "body": text,
            "user": {"login": "sam", "type": "User"},
            "head": {"sha": f"{number:040x}", "repo": {"full_name": REPO}},
        } | changed
        self.pulls.append(pull)
        if state:
            self.status(pull, state, "2027-01-10T09:00:00Z")
        return pull

    def status(self, pull: dict, state: str, at: str, context="compost/ready") -> None:
        held = self.statuses.setdefault(pull["head"]["sha"], [])
        held.insert(0, {"context": context, "state": state, "created_at": at})

    def comment(self, pull: dict, login: str | None, at: str, reply_to=None) -> None:
        said = {
            "user": {"login": login} if login else None,
            "created_at": at,
            "in_reply_to_id": reply_to,
        }
        self.comments.setdefault(pull["number"], []).append(said)

    def get(self, path: str) -> list:
        path, _, query = path.partition("?")
        page = int(query.rsplit("page=", 1)[1])
        part = path.removeprefix(f"repos/{REPO}/")
        if part == "pulls":
            assert "state=closed" in query
            held = self.pulls
        elif part.endswith("/commits"):
            number = int(part.split("/")[1])
            head = self.pulls[number - 1]["head"]["sha"]
            held = [{"sha": sha} for sha in [*self.pushed.get(number, []), head]]
        elif part.startswith("commits/"):
            held = self.statuses.get(part.split("/")[1], [])
        else:
            held = self.comments.get(int(part.split("/")[1]), [])
        return held[(page - 1) * 100 : page * 100]

    def count(self, capsys, *argv: str, today=date(2027, 1, 20)) -> list[str]:
        assert (
            ready_count.main(["--since", "2027-01-02", *argv, REPO], get=self.get, today=today) == 0
        )
        return capsys.readouterr().out.splitlines()


@pytest.fixture
def github() -> GitHub:
    return GitHub()


def test_ac23_each_pull_request_says_what_was_proven_upheld_and_raised_later(github, capsys):
    text = body(
        ("blocker", "fixed"),
        ("major", "parked"),
        ("major", "refuted"),
        ("minor", "fixed"),
        rounds=2,
    )
    pull = github.merge(text=text)
    github.comment(pull, None, "2027-01-10T09:30:00Z")
    github.comment(pull, "linear[bot]", "2027-01-10T08:30:00Z")
    github.comment(pull, "linear[bot]", "2027-01-10T09:30:00Z", reply_to=5)
    github.comment(pull, "sam", "2027-01-10T09:31:00Z")
    assert github.count(capsys) == [
        "acme/app#1: proven, 2 upheld in 2 rounds, 1 raised later",
        "1 merged, 1 proven at the commit that merged. Compost's review upheld 2 blockers and majors in 2 rounds. "
        "Others raised 1 problems after the proof.",
        "Not due yet: 1 of 20 have merged, and the date is 2027-02-14.",
    ]


def test_ac23_a_problem_raised_after_the_first_proof_counts_though_its_fix_was_proven_again(
    github, capsys
):
    pull = github.merge()
    github.pushed[1] = [BASE]
    github.statuses[BASE] = [
        {"context": "compost/ready", "state": "success", "created_at": "2027-01-10T07:00:00Z"}
    ]
    github.comment(pull, "linear[bot]", "2027-01-10T08:00:00Z")
    assert github.count(capsys)[0].endswith("1 raised later")


def test_ac23_what_counts_is_the_status_the_last_commit_had_when_it_merged(github, capsys):
    late = github.merge(state="failure")
    github.status(late, "success", "2027-01-10T11:00:00Z")
    lost = github.merge()
    github.status(lost, "failure", "2027-01-10T09:30:00Z")
    github.status(lost, "success", "2027-01-10T09:45:00Z", context="ci/other")
    withdrawn = github.merge()
    for _ in range(100):
        github.status(withdrawn, "success", "2027-01-10T09:00:00Z", context="ci/other")
    github.status(withdrawn, "failure", "2027-01-10T09:00:00Z")
    github.merge(state=None, text=None)
    github.merge(state=None, text="<!-- compost-proof 1 {cut")
    assert [line.split(": ")[1].split(",")[0] for line in github.count(capsys)[:5]] == [
        "not proven"
    ] * 5


def test_ac23_forks_bots_unmerged_and_older_pull_requests_are_left_out(github, capsys):
    github.merge(head={"sha": HEAD, "repo": {"full_name": "sam/app"}})
    github.merge(head={"sha": HEAD, "repo": None})
    github.merge(user={"login": "dependabot[bot]", "type": "Bot"})
    github.merge(at=None)
    github.merge(at="2027-01-01T23:59:59Z")
    assert github.count(capsys)[0].startswith("0 merged, 0 proven")


def test_every_page_of_pull_requests_is_read(github, capsys):
    for _ in range(100):
        github.merge(at="2027-01-01T00:00:00Z")
    github.merge()
    assert github.count(capsys)[0].startswith("acme/app#101: proven")


UPHELD = body(("major", "fixed"))
ON_THE_DAY = date(2027, 2, 14)


@pytest.mark.parametrize(
    ("proven", "missing", "upheld", "today", "due", "said"),
    [
        pytest.param(16, 4, 3, date(2027, 1, 20), None, "Keep it", id="both-bars-just-met"),
        pytest.param(15, 5, 3, date(2027, 1, 20), None, "Remove it", id="too-few-proven"),
        pytest.param(16, 4, 2, date(2027, 1, 20), None, "Remove it", id="too-few-upheld"),
        pytest.param(19, 0, 5, date(2027, 2, 13), None, "Not due yet: 19 of 20", id="a-day-early"),
        pytest.param(10, 0, 2, ON_THE_DAY, None, "Keep it", id="ten-on-the-day-scaled-to-twenty"),
        pytest.param(9, 0, 2, ON_THE_DAY, None, "Too few to judge: only 9", id="nine-on-the-day"),
        pytest.param(9, 0, 2, date(2027, 3, 14), "2027-03-14", "Keep it", id="nine-a-month-later"),
        pytest.param(
            0, 0, 0, date(2027, 3, 14), "2027-03-14", "Remove it", id="none-a-month-later"
        ),
    ],
)
def test_ac23_the_check_is_kept_only_when_both_bars_are_met(
    github, capsys, proven, missing, upheld, today, due, said
):
    for n in range(proven):
        github.merge(text=UPHELD if n < upheld else body())
    for _ in range(missing):
        github.merge(state="failure", text=body())
    assert github.count(capsys, *(["--due", due] if due else []), today=today)[-1].startswith(said)


def test_gh_is_asked_for_the_path_and_read_as_json(tmp_path, monkeypatch):
    fake = tmp_path / "gh"
    fake.write_text('#!/bin/sh\n[ "$1" = api ] && printf \'["%s"]\' "$2"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert ready_count.gh("repos/acme/app/pulls") == ["repos/acme/app/pulls"]
