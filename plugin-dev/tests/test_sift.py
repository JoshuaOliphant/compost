# ABOUTME: Tests sift.py: the candidate listing compost:sift reads, with its open-batch row, candidates oldest first,
# ABOUTME: and skip reasons, from a Linear findings snapshot and from GitHub's issues endpoint behind its CLI.
import ast
import json
from pathlib import Path

import pytest
import sift
import tracker
from conftest import Forge

ORIGIN = "origin\tgit@github.com:me/proj.git (fetch)\norigin\tgit@github.com:me/proj.git (push)\n"


def github_forge(listing=(), **fields):
    """A Forge for sift's runs: the repo's origin remote, and `listing` as GitHub's open issues."""
    return Forge(fields.pop("issues", {}), listing=listing, remotes=fields.pop("remotes", ORIGIN), **fields)


def linear(identifier, filed="2026-12-01", **fields):
    """An open Backlog issue as the findings snapshot holds it; `fields` override or add."""
    raw = {
        "identifier": identifier,
        "title": f"Finding {identifier}",
        "state": "Backlog",
        "stateType": "backlog",
        "labels": [],
        "createdAt": f"{filed}T08:00:00.000Z",
        "parent": None,
        "children": [],
        "blockedBy": [],
    }
    return {**raw, **fields}


def listing(tmp_path, issues, branches=(), extra=(), capsys=None, blockers=None):
    path = tmp_path / "findings.json"
    path.write_text(json.dumps({"issues": issues} | ({} if blockers is None else {"blockers": blockers})))
    code = sift.main(
        ["candidates", "--tracker", "linear", "--snapshot", str(path), *extra], github_forge(branches=branches)
    )
    return code, capsys.readouterr()


def test_ac1_linear_candidates_are_listed_oldest_first_with_the_day_filed(tmp_path, capsys):
    issues = [
        linear("OLI-30", "2026-12-10", title="Newest  finding\nwith a break"),
        linear("OLI-20", "2026-11-24"),
        linear("OLI-26", "2026-12-02"),
        linear("OLI-25", "2026-12-02", stateType=None),
        linear("OLI-27", createdAt="2026-12-03T23:30:00-08:00"),
    ]
    code, said = listing(tmp_path, issues, branches=["main", "x/oli-300-other"], capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == [
        "OLI-20 candidate: filed 2026-11-24, Finding OLI-20",
        "OLI-25 candidate: filed 2026-12-02, Finding OLI-25",
        "OLI-26 candidate: filed 2026-12-02, Finding OLI-26",
        "OLI-27 candidate: filed 2026-12-04, Finding OLI-27",
        "OLI-30 candidate: filed 2026-12-10, Newest finding with a break",
    ]


@pytest.mark.parametrize(
    ("fields", "branches", "reason"),
    [
        ({"parent": "OLI-10"}, [], "under its parent OLI-10"),
        ({"children": ["OLI-41"]}, [], "has sub-issues"),
        ({"labels": ["repo:compost", "Spec"]}, [], "carries the Spec label"),
        ({"labels": ["map"]}, [], "carries the map label"),
        ({"labels": ["decision"]}, [], "carries the decision label"),
        ({"labels": ["ready-for-human"]}, [], "carries the ready-for-human label"),
        ({"state": "Todo", "stateType": "unstarted"}, [], "in state Todo"),
        ({"state": "In Review", "stateType": None}, [], "in state In Review"),
        ({"state": "Backlog", "stateType": "started"}, [], "in state Backlog"),
        ({"state": None, "stateType": "triage"}, [], "in state triage"),
        ({"state": None, "stateType": None}, [], "in state unknown"),
        ({"blockedBy": ["OLI-50", "OLI-51"]}, [], "blocked by OLI-50"),
        ({"blockedBy": ["OLI-77"]}, [], "blocked by OLI-77 (not in the snapshot)"),
        ({"description": "Blocked by #50\n\n```\nBlocked by #52\n```"}, [], "blocked by OLI-50"),
        ({"description": "Blocked by OLI-50\n\n```\nBlocked by OLI-52\n```"}, [], "blocked by OLI-50"),
        (
            {
                "description": '## Blocked by\n\n- ENG-5: the export\n- <issue id="e6" label="ENG-6" href="https://x" />\n'
            },
            [],
            "blocked by ENG-5 (not in the snapshot), ENG-6 (not in the snapshot)",
        ),
        (
            {
                "description": 'Blocked by <issue id="d2" label="OLI-50" '
                'href="https://linear.app/oliphant/issue/OLI-50/store-the-findings" />'
            },
            [],
            "blocked by OLI-50",
        ),
        ({}, ["josh/oli-40-fix-it"], "has a branch josh/oli-40-fix-it"),
    ],
    ids=[
        "has a parent",
        "has sub-issues",
        "spec label, any case",
        "map label",
        "decision label",
        "ready-for-human label",
        "not in Backlog",
        "state name alone",
        "a Backlog name on a started type",
        "state type alone",
        "no state at all",
        "an open blocker, a closed one dropped",
        "a blocker the snapshot leaves out",
        "a blocker its description names",
        "a blocker its description names by identifier",
        "another team's blocker in a description section",
        "a blocker Linear's own mention names",
        "a remote branch",
    ],
)
def test_ac2_an_issue_that_is_not_a_single_finding_is_skipped_with_its_reason(
    tmp_path, capsys, fields, branches, reason
):
    issues = [
        linear("OLI-51", state="Done", stateType="completed"),
        linear("OLI-40", **fields),
        linear("OLI-50", state="In Progress", stateType="started"),
        linear("OLI-52", state="Duplicate", stateType=None),
    ]
    code, said = listing(tmp_path, issues, branches=branches, capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == [f"OLI-40 skip: {reason}", "OLI-50 skip: in state In Progress"]


def test_ac3_an_open_batch_is_the_first_row_with_the_day_it_was_opened(tmp_path, capsys):
    issues = [
        linear("OLI-20", "2026-11-24"),
        linear("OLI-60", "2026-12-15", labels=["Batch"], children=["OLI-61"], state="In Progress", stateType="started"),
        linear("OLI-61", "2026-12-01", parent="OLI-60"),
    ]
    code, said = listing(tmp_path, issues, capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == [
        "OLI-60 batch: open since 2026-12-15",
        "OLI-20 candidate: filed 2026-11-24, Finding OLI-20",
        "OLI-61 skip: under its parent OLI-60",
    ]


def test_skips_come_in_issue_order_whatever_day_each_was_filed(tmp_path, capsys):
    issues = [linear("OLI-50", "2026-11-01", labels=["spec"]), linear("OLI-40", "2026-12-01", parent="OLI-10")]
    code, said = listing(tmp_path, issues, capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == ["OLI-40 skip: under its parent OLI-10", "OLI-50 skip: carries the spec label"]


def test_an_issue_another_names_as_its_parent_has_sub_issues_whatever_its_own_children_say(tmp_path, capsys):
    issues = [linear("OLI-10", children=[]), linear("OLI-11", parent="OLI-10")]
    code, said = listing(tmp_path, issues, capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == ["OLI-10 skip: has sub-issues", "OLI-11 skip: under its parent OLI-10"]


def test_a_blocker_the_snapshot_holds_for_its_state_alone_gets_no_row(tmp_path, capsys):
    issues = [linear("OLI-40", blockedBy=["OLI-900"]), linear("OLI-41", blockedBy=["OLI-901"])]
    blockers = [
        {"identifier": "OLI-900", "state": "Done", "stateType": "completed"},
        {"identifier": "OLI-901", "state": "Backlog", "stateType": "backlog"},
    ]
    code, said = listing(tmp_path, issues, capsys=capsys, blockers=blockers)
    assert code == 0
    assert said.out.splitlines() == [
        "OLI-40 candidate: filed 2026-12-01, Finding OLI-40",
        "OLI-41 skip: blocked by OLI-901",
    ]


def test_the_batch_and_hold_labels_can_be_named(tmp_path, capsys):
    issues = [linear("OLI-20", labels=["spec"]), linear("OLI-21", labels=["Drain"]), linear("OLI-22", labels=["hold"])]
    code, said = listing(tmp_path, issues, extra=["--batch-label", "DRAIN", "--hold-labels", "hold, "], capsys=capsys)
    assert code == 0
    assert said.out.splitlines() == [
        "OLI-21 batch: open since 2026-12-01",
        "OLI-20 candidate: filed 2026-12-01, Finding OLI-20",
        "OLI-22 skip: carries the hold label",
    ]


def github(number, filed="2026-12-01", association="OWNER", repo="me/proj", **fields):
    """An open issue as GitHub's issues endpoint lists it; `fields` override or add."""
    raw = {
        "number": number,
        "repository_url": f"https://api.github.com/repos/{repo}",
        "state": "open",
        "title": f"Finding {number}",
        "body": "",
        "labels": [],
        "created_at": f"{filed}T08:00:00Z",
        "author_association": association,
    }
    return {**raw, **fields}


# A report that quotes sample issue text in fences: none of it names this issue's parent, sub-issues or blockers.
FENCED = (
    "The sample below was read as structure.\n\n"
    "```md\nPart of #1\n- [ ] #5 Listed child\nBlocked by #5\n```\n\n"
    "~~~~\n## Parent\n\n#1\n~~~\nstill fenced\n~~~~\n"
)


def test_ac4_github_issues_are_listed_by_the_same_rules(capsys, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    forge = github_forge(
        [
            github(1, "2026-11-01", body="## Slices\n- [ ] #3 Listed child\n- [x] #99 Closed child\n"),
            github(2, "2026-11-02", pull_request={"url": "https://api.github.com/repos/me/proj/pulls/2"}),
            github(3, "2026-11-03"),
            github(4, "2026-11-04", association="NONE"),
            github(5, "2026-11-05"),
            github(6, "2026-11-06", association="CONTRIBUTOR"),
            github(7, "2026-11-07", association="MEMBER", body="Part of #1\n\nDetails."),
            github(8, "2026-11-08", association="COLLABORATOR", body="## Parent\n\n#1\n\n## What to build\n\nIt."),
            github(9, "2026-11-09", parent_issue_url="https://api.github.com/repos/me/proj/issues/1"),
            github(10, "2026-11-10", sub_issues_summary={"total": 2, "completed": 0, "percent_completed": 0}),
            github(11, "2026-11-11", labels=[{"name": "spec"}]),
            github(12, "2026-11-12", body="Blocked by #5, #2 and #98"),
            github(13, "2026-11-13"),
            github(14, "2026-11-14", labels=[{"name": "batch"}], body=None, title=None),
            github(15, "2026-11-15", body="## Notes\n\nSee #1.\n\n## Parent\n\nNone yet.", title=None),
            github(16, "2026-11-16", association=None, labels=[{"name": "batch"}]),
            github(17, "2026-11-17", association="NONE", body="Part of #1"),
            github(18, "2026-11-18", body=FENCED),
        ],
        branches=["main", "13-fix-it"],
        issues={10: {"sub_issues": [github(30), github(31)]}},
    )
    assert sift.main(["candidates", "--tracker", "github"], forge) == 0
    said = capsys.readouterr()
    assert said.out.splitlines() == [
        "#14 batch: open since 2026-11-14",
        "#5 candidate: filed 2026-11-05, Finding 5",
        "#15 candidate: filed 2026-11-15, ",
        "#18 candidate: filed 2026-11-18, Finding 18",
        "#1 skip: has sub-issues",
        "#3 skip: under its parent #1",
        "#4 skip: filed by an outside account (none)",
        "#6 skip: filed by an outside account (contributor)",
        "#7 skip: under its parent #1",
        "#8 skip: under its parent #1",
        "#9 skip: under its parent #1",
        "#10 skip: has sub-issues",
        "#11 skip: carries the spec label",
        "#12 skip: blocked by #2, #5",
        "#13 skip: has a branch 13-fix-it",
        "#16 skip: filed by an outside account (none)",
        "#17 skip: filed by an outside account (none)",
    ]
    assert said.err == ""
    assert ["gh", "api", "--paginate", "repos/me/proj/issues?state=open&per_page=100"] in forge.calls


def test_a_native_sub_issue_in_another_repo_is_noted_and_its_parent_still_has_sub_issues(capsys, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    summary = {"total": 1, "completed": 0, "percent_completed": 0}
    forge = github_forge(
        [github(5, sub_issues_summary=summary)], issues={5: {"sub_issues": [github(7, repo="me/other")]}}
    )
    assert sift.main(["candidates", "--tracker", "github"], forge) == 0
    said = capsys.readouterr()
    assert said.out.splitlines() == ["#5 skip: has sub-issues"]
    assert said.err == "sift.py: #5's sub-issue me/other#7 is in another repo; it is left out\n"


def test_sift_reads_through_tracker_and_imports_nothing_from_frontier():
    tree = ast.parse(Path(sift.__file__).read_text())
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert "tracker" in imported and "frontier" not in imported


def test_github_in_a_fork_says_which_repo_gh_would_read(capsys, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    forge = github_forge([github(5)], remotes=ORIGIN + "upstream\thttps://github.com/them/proj (fetch)\n")
    assert sift.main(["candidates", "--tracker", "github"], forge) == 0
    said = capsys.readouterr()
    assert said.out.splitlines() == ["#5 candidate: filed 2026-12-01, Finding 5"]
    assert said.err.startswith("sift.py: gh's {owner}/{repo} reads the `upstream` remote (them/proj)")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--tracker", "linear"], "--tracker linear needs it"),
        (["--tracker", "github", "--snapshot", "SNAP"], "--snapshot goes with --tracker linear"),
        (["--tracker", "gitlab"], "the gitlab tracker is not supported yet"),
        (["--tracker", "local"], "the local tracker is not supported yet"),
    ],
    ids=["linear with no snapshot", "a snapshot for github", "gitlab", "local"],
)
def test_ac5_a_tracker_the_listing_cannot_read_is_a_usage_error_with_no_rows(tmp_path, capsys, args, message):
    snapshot = tmp_path / "findings.json"
    snapshot.write_text(json.dumps({"issues": [linear("OLI-20")]}))
    forge = github_forge([github(5)])
    assert sift.main(["candidates", *[str(snapshot) if a == "SNAP" else a for a in args]], forge) == 2
    said = capsys.readouterr()
    assert said.out == ""
    assert message in said.err and said.err.startswith("sift.py: ")
    assert forge.calls == []


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "cannot read the Linear snapshot"),
        (json.dumps({"issues": [linear("OLI-20", createdAt=None)]}), "OLI-20 has no readable day it was filed"),
        (json.dumps({"issues": [linear("seventeen")]}), "not a Linear identifier"),
    ],
    ids=["not json", "no day filed", "a bad identifier"],
)
def test_a_snapshot_the_listing_cannot_read_exits_one_with_no_rows(tmp_path, capsys, text, message):
    snapshot = tmp_path / "findings.json"
    snapshot.write_text(text)
    assert sift.main(["candidates", "--tracker", "linear", "--snapshot", str(snapshot)], github_forge()) == 1
    said = capsys.readouterr()
    assert said.out == "" and message in said.err


def test_a_failed_command_exits_one(capsys, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)

    def failing(args):
        raise tracker.TrackerError("gh api repos failed: no network")

    assert sift.main(["candidates", "--tracker", "github"], failing) == 1
    assert capsys.readouterr().err == "sift.py: gh api repos failed: no network\n"


def test_the_snapshot_the_linear_reference_gives_lists_the_candidate_row_the_skill_shows(tmp_path, capsys):
    """Holds the documented snapshot format to the code: a field the reference renames stops listing its example."""
    skills = Path(sift.__file__).resolve().parents[1] / "skills"
    reference = (skills / "setup" / "references" / "issue-tracker-linear.md").read_text()
    section = reference.split("## Reading the backlog with `sift.py`", 1)[1]
    snapshot = json.loads(section.split("```json\n", 1)[1].split("```", 1)[0])
    assert "sift.py candidates --tracker linear --snapshot <file>" in " ".join(section.split())
    code, said = listing(tmp_path, snapshot["issues"], capsys=capsys, blockers=snapshot["blockers"])
    assert code == 0
    [row] = said.out.splitlines()
    assert row == "OLI-431 candidate: filed 2026-11-30, The stop guard logs a stop it allowed twice"
    assert row in (skills / "sift" / "SKILL.md").read_text()
