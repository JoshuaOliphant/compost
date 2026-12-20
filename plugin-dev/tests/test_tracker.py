# ABOUTME: Tests tracker.py: how each tracker's issue text reads as sub-issues and blockers, Linear identifiers and
# ABOUTME: branch names, issue keys, times, and the git and CLI calls every tracker shares.
import json
import subprocess
from datetime import UTC, datetime

import frontier
import pytest
import sift
import tracker
from conftest import Forge
from tracker import Key, SubIssue


def github(body: str) -> tracker.Tracker:
    return tracker.open_tracker("github", Forge({1: {"body": body, "comments": []}}), None)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Blocked by #3, #5", {3, 5}),
        ("**Blocked by:** #41: refunds for 2 orders", {41}),
        ("Status: ready-for-agent\nBlocked by: 01, 03", {1, 3}),
        ("## Blocked by\n\n- #41: Refunds can be issued\n- #42: Orders\n\n## Files\n- 7 files", {41, 42}),
        ("## Blocked by\n\nNone (can start immediately)\n", set()),
        ("Blocked by: none", set()),
        ("Blocked by #3\n\n```md\nBlocked by #5\n```\n", {3}),
        ("Blocked by #3\n  ```md\nBlocked by #5\n```js\nBlocked by #6\n  ```\nBlocked by #7\n", {3, 7}),
        ("## Background\n\n- #9: the old greeter\n\n## Blocked by\n\n- #4: Store\n", {4}),
        ("```py``` is inline code\nBlocked by #8\n", {8}),
    ],
    ids=[
        "inline forge",
        "bold with a title",
        "local file numbers",
        "section bullets",
        "section saying none",
        "none",
        "a sample in a fence",
        "an indented fence closes only on its bare marker",
        "a section sorting before the blockers",
        "inline code at a line's start opens no fence",
    ],
)
def test_blockers_read_every_form_slice_writes(body, expected):
    assert github(body).thread("#1").issue.blocked_by == {Key(n) for n in expected}


def test_the_parent_checklist_lists_slices_and_skips_acceptance_criteria_boxes():
    body = "- [ ] **AC-1: greets**\n- [x] #13 Greet\n- [ ] [14-greet-all](issues/14-greet-all.md)\n* [X] 02 Local\n"
    assert github(body).thread("#1").issue.sub_issues == (
        SubIssue(Key(13), True),
        SubIssue(Key(14), False),
        SubIssue(Key(2), True),
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-11-13T11:00:00Z", datetime(2026, 11, 13, 11, tzinfo=UTC)),
        ("2026-11-13T11:00", datetime(2026, 11, 13, 11, tzinfo=UTC)),
        ("soon", None),
    ],
    ids=["zulu", "naive is UTC", "garbage"],
)
def test_parse_time(text, expected):
    assert tracker.parse_time(text) == expected


def test_a_key_reads_as_the_tracker_writes_it():
    assert (str(Key(17, "OLI")), str(Key(12))) == ("OLI-17", "#12")


MENTION = '<issue id="d2" label="OLI-5" href="https://linear.app/oliphant/issue/OLI-5/fix-eng-12-regression" />'


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Blocked by OLI-5", {"OLI-5"}),
        ("Blocked by: OLI-5, ENG-6 and OLI-7", {"OLI-5", "ENG-6", "OLI-7"}),
        (f"Blocked by {MENTION}", {"OLI-5"}),
        ("Blocked by OLI-5 (see ENG-2 for context)", {"OLI-5"}),
        ("Blocked by OLI-5: the export", {"OLI-5"}),
        ("Blocked by: none, UTF-8 fix landed", set()),
        ("Blocked by #5 and OLI-5", {"OLI-5"}),
        ("Blocked by OLI-5. The export waits too.", {"OLI-5"}),
        ("## Blocked by\n\n1. #9\n+ OLI-5\n", {"OLI-9", "OLI-5"}),
        (
            "## Blocked by\n\n- **OLI-5**: export\n- [ENG-6](https://linear.app/x)\n1. OLI-7\n"
            "- the store, OLI-8\n- ISO-8601 parsing\n",
            {"OLI-5", "ENG-6", "OLI-7", "OLI-8"},
        ),
        ("Blocked by #9\n\n```\nBlocked by OLI-5\n```\n", {"OLI-9"}),
    ],
    ids=[
        "an identifier",
        "a list across teams",
        "Linear's own mention",
        "a parenthetical names nothing more",
        "a title after a colon",
        "a word that only looks like an identifier",
        "the same issue twice",
        "a sentence that ends after the identifier",
        "numbered and plus bullets, by number or identifier",
        "section bullets with emphasis, links, numbers and a lead-in",
        "a sample in a fence",
    ],
)
def test_a_linear_description_names_blockers_by_identifier(tmp_path, description, expected):
    snapshot = tmp_path / "linear.json"
    snapshot.write_text(json.dumps({"issues": [{"identifier": "OLI-1", "state": "Todo", "description": description}]}))
    issue = tracker.open_tracker("linear", Forge({}), snapshot).thread("OLI-1").issue
    assert {str(key) for key in issue.blocked_by} == expected


def test_a_linear_identifier_needs_a_number_and_a_bare_branch_still_matches(tmp_path):
    snapshot = tmp_path / "linear.json"
    snapshot.write_text(json.dumps({"issues": [{"identifier": "seventeen", "state": "Todo"}]}))
    with pytest.raises(tracker.TrackerError, match="not a Linear identifier"):
        tracker.open_tracker("linear", Forge({}), snapshot).thread("seventeen")
    assert tracker.branch_for(Key(17, "OLI"), ["17-slug", "x/oli-17-slug", "oli-171-slug"]) == "17-slug"
    assert tracker.branch_for(Key(17), ["x/oli-17-slug"]) is None


def test_run_command_turns_a_failure_into_a_tracker_error():
    assert tracker.run_command(["echo", "hi"]) == "hi\n"
    with pytest.raises(tracker.TrackerError, match="git rev-parse --verify failed: fatal"):
        tracker.run_command(["git", "rev-parse", "--verify", "no-such-ref-anywhere"])
    with pytest.raises(tracker.TrackerError, match="no-such-binary-xyz failed"):
        tracker.run_command(["no-such-binary-xyz"])


def test_branches_reads_origin_heads_from_real_git(tmp_path, monkeypatch):
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    git = ["git", "-C", str(clone), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "HEAD:refs/heads/14-export", "HEAD:refs/heads/main"], check=True)
    monkeypatch.chdir(clone)
    assert sorted(tracker.branches(tracker.run_command)) == ["14-export", "main"]


def test_ac8_one_linear_snapshot_serves_frontier_and_sift(tmp_path, capsys):
    def issue(identifier, filed, **fields):
        return {
            "identifier": identifier,
            "title": f"Issue {identifier}",
            "state": "Backlog",
            "stateType": "backlog",
            "labels": [],
            "createdAt": f"{filed}T08:00:00Z",
            "parent": None,
            "children": [],
            "blockedBy": [],
            "description": "",
            "comments": [],
        } | fields

    path = tmp_path / "snapshot.json"
    issues = [
        issue("OLI-10", "2026-12-01", children=["OLI-11", "OLI-13"], description="## Slices\n\n- [ ] OLI-11 Store\n"),
        issue("OLI-11", "2026-12-02", parent="OLI-10", state="Todo", stateType="unstarted", blockedBy=["OLI-900"]),
        issue("OLI-12", "2026-12-03", blockedBy=["OLI-900"]),
    ]
    path.write_text(
        json.dumps(
            {
                "issues": issues,
                "blockers": [
                    {"identifier": "OLI-900", "state": "Shipped", "stateType": "completed"},
                    {"identifier": "OLI-13", "state": "In Progress", "stateType": "started"},
                ],
            }
        )
    )
    flags = ["--tracker", "linear", "--snapshot", str(path)]
    now = datetime(2026, 12, 5, tzinfo=UTC)
    assert frontier.main(["issues", "OLI-10", *flags, "--session", "s-me"], Forge({}), now) == 0
    assert capsys.readouterr().out.splitlines() == [
        "#11 frontier: no branch yet: push one at the feature SHA and post Started"
    ]
    assert sift.main(["candidates", *flags], Forge({})) == 0
    assert capsys.readouterr().out.splitlines() == [
        "OLI-12 candidate: filed 2026-12-03, Issue OLI-12",
        "OLI-10 skip: has sub-issues",
        "OLI-11 skip: under its parent OLI-10",
    ]
