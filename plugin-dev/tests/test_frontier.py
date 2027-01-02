# ABOUTME: Tests frontier.py: implement's issue states (done, blocked, taken, frontier, ready-for-human), claim liveness
# ABOUTME: keyed to the claimant, map-decision claims, and its CLI over the GitHub, GitLab, Linear, and local trackers.
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import frontier
import pytest
import tracker
import transcript
from conftest import Forge
from tracker import Comment, Family, Issue, Key, Stage, State, SubIssue, Thread

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=UTC)
FRESH = NOW - timedelta(hours=2)
STALE = NOW - timedelta(days=2)
PARENT = ((10, True), (11, False), (12, False), (13, False))


def said(body: str, session: str | None = None, at: datetime = FRESH) -> Comment:
    return Comment(body + (f"\n\ncompost-session: {session}" if session else ""), at, session)


def issue(number: int, *comments: Comment, blocked_by=(), closed=False, labels=(), sub_issues=()) -> Thread:
    state = State(Stage.CLOSED, "closed") if closed else State(Stage.BACKLOG, "open")
    listed = tuple(SubIssue(Key(n), ticked) for n, ticked in sub_issues)
    blockers = frozenset(Key(n) for n in blocked_by)
    return Thread(Issue(Key(number), "", state, tuple(labels), None, None, None, listed, blockers), comments)


def rows(subs, branches=(), parent_comments=(), me="s-me", parent=PARENT):
    family = Family(issue(1, *parent_comments, sub_issues=parent), {sub.issue.key: sub for sub in subs})
    return {row.number: row for row in frontier.states(family, list(branches), me, NOW)}


def test_ticked_or_closed_is_done_and_unblocks_what_waits_on_it():
    got = rows([issue(10), issue(11, blocked_by=[10]), issue(12, blocked_by=[13]), issue(13, closed=True)])
    assert [(n, r.state) for n, r in got.items()] == [(10, "done"), (11, "frontier"), (12, "frontier"), (13, "done")]
    assert got[10].why == "ticked on the parent" and got[13].why == "closed"


def test_an_open_unticked_blocker_blocks_and_ready_for_human_is_left_out():
    got = rows([issue(10), issue(11, blocked_by=[12]), issue(12), issue(13, labels=["ready-for-human"])])
    assert (got[11].state, got[11].why) == ("blocked", "waits on #12")
    assert got[13].state == "ready-for-human"


OTHER_STARTED = said("Started 11-greet-all", "s-other")


@pytest.mark.parametrize(
    ("branches", "comments", "parent_comments", "state", "why"),
    [
        ([], [], [], "frontier", "no branch yet"),
        (["11-greet-all"], [OTHER_STARTED], [], "taken", "s-other is live"),
        (["11-everyone"], [OTHER_STARTED], [], "taken", "s-other is live"),
        (["11-greet-all"], [said("Started 11-greet-all", "s-other", STALE)], [], "frontier", "claim expired (s-other"),
        (["11-greet-all"], [said("Started 11-greet-all", "s-me")], [], "frontier", "your branch"),
        (["11-greet-all"], [], [], "frontier", "no live session posted Started"),
        (
            ["11-greet-all"],
            [said("Started 11-greet-all", "s-dead", STALE)],
            [said("Review round 1", "s-me")],
            "frontier",
            "claim expired",
        ),
        (
            ["11-greet-all"],
            [said("Started 11-greet-all", "s-other", STALE)],
            [said("Ruling: use a dict", "s-other")],
            "taken",
            "s-other is live",
        ),
        (["111-other", "1-x"], [], [], "frontier", "no branch yet"),
    ],
    ids=[
        "no branch",
        "another live session's branch",
        "matched by prefix whatever the slug",
        "claimant silent a day",
        "this session's own",
        "branch with no Started comment",
        "my own comments don't keep a dead claim alive",
        "the claimant's comment elsewhere keeps it live",
        "11 matches neither 111- nor 1-",
    ],
)
def test_a_branch_is_taken_only_while_the_session_that_started_it_is_live(
    branches, comments, parent_comments, state, why
):
    got = rows([issue(10), issue(11, *comments), issue(12), issue(13)], branches, parent_comments)[11]
    assert got.state == state
    assert why in got.why


def test_the_earliest_live_start_holds_so_a_late_starter_backs_off_on_its_recheck():
    first = said("Started 11-x", "s-a", FRESH - timedelta(minutes=5))
    late = said("Started 11-y", "s-b", FRESH)
    subs = [issue(10), issue(11, first, late), issue(12), issue(13)]
    as_b = rows(subs, ["11-x", "11-y"], me="s-b")[11]
    assert (as_b.state, as_b.branch) == ("taken", "11-x")
    assert rows(subs, ["11-x", "11-y"], me="s-a")[11].why.startswith("your branch (claimed by s-a)")


def test_a_start_after_the_holder_went_silent_a_day_takes_over_for_good():
    dead = said("Started 11-x", "s-a", STALE)
    taken_over = said("Started 11-y", "s-b", FRESH - timedelta(hours=1))
    back = said("Ruling: I'm back", "s-a", FRESH)
    got = rows([issue(10), issue(11, dead, taken_over, back), issue(12), issue(13)], ["11-x", "11-y"])[11]
    assert (got.state, got.branch, got.why) == ("taken", "11-y", "s-b is live (last comment 2026-11-13 09:00Z)")


def test_a_holder_that_restarts_on_a_new_slug_moves_its_claim_to_the_new_branch():
    first = said("Started 11-x", "s-a", FRESH - timedelta(hours=1))
    again = said("Started 11-x-v2", "s-a", FRESH)
    got = rows([issue(10), issue(11, first, again), issue(12), issue(13)], ["11-x", "11-x-v2"])[11]
    assert (got.state, got.branch) == ("taken", "11-x-v2")


def test_the_branch_shown_is_the_one_the_claimant_started_when_slugs_differ():
    subs = [issue(10), issue(11, said("Started 11-b", "s-other")), issue(12), issue(13)]
    assert rows(subs, ["11-a", "11-b"])[11].branch == "11-b"


def test_a_session_this_one_resumed_counts_as_this_one_and_so_does_its_own_resume():
    resumed = said("Resumed from the status comment.\nResumes: s-old", "s-mid")
    again = said("Resumed again.\nResumes: s-mid", "s-me")
    subs = [issue(10), issue(11, said("Started 11-a", "s-old")), issue(12), issue(13)]
    assert rows(subs, ["11-a"], [resumed, again])[11].why.startswith("your branch (claimed by s-old)")


def test_an_issue_on_the_checklist_that_could_not_be_read_is_an_error():
    with pytest.raises(tracker.TrackerError, match="#11 is on the parent's checklist"):
        rows([issue(10)])


@pytest.mark.parametrize(
    ("comments", "winner"),
    [
        ([said("Claimed by s-a", at=FRESH - timedelta(minutes=1)), said("Claimed by s-b")], "s-a"),
        ([said("Claimed by s-a", at=STALE), said("Claimed by s-b")], "s-b"),
        ([said("Claimed by s-a", at=STALE), said("Claimed by s-b"), said("Progress: read the API", "s-a")], "s-b"),
        (
            [
                said("Claimed by s-a", at=STALE),
                said("Progress", "s-a", FRESH - timedelta(hours=1)),
                said("Claimed by s-b"),
            ],
            "s-a",
        ),
        ([said("Claimed by s-a", at=STALE)], None),
        ([said("A question for whoever picks this up")], None),
        ([Comment("Status: claimed\nClaimed: s-l 2026-11-13T11:00:00Z", None, None)], "s-l"),
        ([Comment("Claimed: s-l 2026-11-10T11:00:00Z", None, None)], None),
        ([Comment("Claimed by s-x", None, None)], None),
    ],
    ids=[
        "earliest live claim wins",
        "a dead earlier claim loses to a live later one",
        "a claimant back from the dead doesn't take it back",
        "a later claim doesn't displace a holder that kept posting",
        "every claim dead",
        "no claims",
        "local claim line with its time",
        "local claim older than a day",
        "a claim with no time is ignored",
    ],
)
def test_the_earliest_claim_whose_claimant_is_live_wins(comments, winner):
    assert frontier.claim_winner(comments, NOW) == winner


ISSUES = {
    1: {
        "body": "- [x] #10 a\n- [ ] #11 b\n- [ ] #12 c\n- [ ] #13 d",
        "comments": [("Ruling\n\ncompost-session: s-other", "2026-11-13T11:00:00Z")],
    },
    10: {"body": "", "comments": []},
    11: {"body": "Blocked by #10", "comments": [("Started 11-b\n\ncompost-session: s-other", "2026-11-12T00:00:00Z")]},
    12: {"body": "Blocked by #11", "labels": ["ready-for-agent"], "comments": []},
    13: {"body": "Blocked by #90", "comments": []},
    90: {"body": "", "state": "closed", "comments": []},
}
EXPECTED = [
    "#10 done: ticked on the parent",
    "#11 taken [11-b]: s-other is live (last comment 2026-11-13 11:00Z)",
    "#12 blocked: waits on #11",
    "#13 frontier: no branch yet: push one at the feature SHA and post Started",
]


@pytest.mark.parametrize("tracker", ["github", "gitlab"])
def test_cli_issues_reads_the_forge_and_prints_each_state(tracker, capsys):
    forge = Forge(ISSUES, ["main", "11-b"])
    assert frontier.main(["issues", "#1", "--tracker", tracker, "--session", "s-me"], forge, NOW) == 0
    assert capsys.readouterr().out.splitlines() == EXPECTED
    assert {call[0] for call in forge.calls} == {"git", "gh" if tracker == "github" else "glab"}


@pytest.mark.parametrize("tracker", ["github", "gitlab"])
def test_cli_issues_ignores_a_blocker_quoted_in_fenced_code(tracker, capsys):
    fenced = {
        1: {"body": "- [ ] #11 a", "comments": []},
        11: {"body": "A sample sub-issue, quoted:\n\n```md\nBlocked by #12\n```\n", "comments": []},
        12: {"body": "", "comments": []},
    }
    assert frontier.main(["issues", "#1", "--tracker", tracker, "--session", "s-me"], Forge(fenced), NOW) == 0
    assert capsys.readouterr().out.splitlines() == [
        "#11 frontier: no branch yet: push one at the feature SHA and post Started"
    ]


def test_cli_issues_on_github_lists_native_sub_issues_after_the_checklist(capsys):
    native = {
        1: {"body": "- [x] #10 a", "sub_issues": [10, 11, 7], "comments": []},
        10: {"body": "", "comments": []},
        11: {"body": "", "comments": []},
        7: {"body": "", "repo": "me/other", "comments": []},
    }
    assert frontier.main(["issues", "#1", "--tracker", "github", "--session", "s-me"], Forge(native), NOW) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == [
        "#10 done: ticked on the parent",
        "#11 frontier: no branch yet: push one at the feature SHA and post Started",
    ]
    assert err == "frontier.py: #1's sub-issue me/other#7 is in another repo; it is left out\n"


FORK = "origin\tgit@github.com:me/proj.git (fetch)\norigin\tgit@github.com:me/proj.git (push)\n"


@pytest.mark.parametrize(
    ("remotes", "gh_repo", "repo", "note"),
    [
        (FORK + "upstream\thttps://github.com/them/proj (fetch)\n", None, "me/proj", "`upstream` remote (them/proj)"),
        (FORK + "github\thttps://github.com/them/proj.git (fetch)\n", None, "me/proj", "`github` remote (them/proj)"),
        (FORK + "upstream\thttps://github.com/acme/proj (fetch)\n", None, "me/proj", "`upstream` remote (acme/proj)"),
        (FORK + "upstream\thttps://github.com/Me/Proj.git (fetch)\n", None, "me/proj", None),
        (
            FORK + "upstream\thttps://github.com/me/proj (fetch)\ngithub\thttps://github.com/them/proj (fetch)\n",
            None,
            "me/proj",
            None,
        ),
        (FORK, None, "me/proj", None),
        ("upstream\thttps://github.com/them/proj (fetch)\n", None, "{owner}/{repo}", None),
        (FORK + "upstream\thttps://github.com/them/proj (fetch)\n", "me/proj", "{owner}/{repo}", None),
    ],
    ids=[
        "upstream fork",
        "github fork",
        "upstream sorting before origin",
        "same repo, other case",
        "upstream is origin, github elsewhere",
        "origin only",
        "no origin",
        "GH_REPO set",
    ],
)
def test_github_reads_origins_repo_and_says_when_gh_would_read_a_parent(
    remotes, gh_repo, repo, note, monkeypatch, capsys
):
    monkeypatch.delenv("GH_REPO", raising=False)
    if gh_repo:
        monkeypatch.setenv("GH_REPO", gh_repo)
    forge = Forge(ISSUES, ["main", "11-b"], remotes=remotes)
    assert frontier.main(["issues", "#1", "--tracker", "github", "--session", "s-me"], forge, NOW) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == EXPECTED
    paths = [arg for call in forge.calls if call[0] == "gh" for arg in call if arg.startswith("repos/")]
    assert paths and all(path.startswith(f"repos/{repo}/issues/") for path in paths)
    assert (f"GH_REPO={repo}" in err and note in err) if note else err == ""


@pytest.mark.parametrize("tracker", ["github", "gitlab"])
def test_cli_claim_on_the_forge_prints_the_winner(tracker, capsys):
    decision = {
        7: {
            "body": "",
            "comments": [("Claimed by s-a", "2026-11-13T10:00:00Z"), ("Claimed by s-b", "2026-11-13T10:01:00Z")],
        }
    }
    assert frontier.main(["claim", "7", "--tracker", tracker], Forge(decision), NOW) == 0
    assert capsys.readouterr().out == "s-a\n"


@pytest.fixture
def local(tmp_path):
    spec = tmp_path / ".scratch" / "greet" / "spec.md"
    (spec.parent / "issues").mkdir(parents=True)
    spec.write_text("# Greet\n## Slices\n- [x] 01 greet\n- [ ] 02 greet all\n- [ ] 03 farewell\n- [ ] 05 wave\n")
    (spec.parent / "issues" / "01-greet.md").write_text("# 01 Greet\nStatus: closed\n")
    (spec.parent / "issues" / "04-hello.md").write_text("# 04 Hello, from an earlier spec\nStatus: closed\n")
    (spec.parent / "issues" / "05-wave.md").write_text("# 05 Wave\nStatus: ready-for-agent\nBlocked by: 04, 07\n")
    (spec.parent / "issues" / "02-greet-all.md").write_text(
        "# 02 Greet all\nStatus: ready-for-agent\nBlocked by: 01\n\n## Comments\n\nStarted 02-greet-all\n"
        "compost-session: s-other 2026-11-13T11:30:00Z\n\nA note tagged with no time\ncompost-session: s-quiet\n\n"
        "A note with no trailer yet\n"
    )
    (spec.parent / "issues" / "03-farewell.md").write_text("# 03 Farewell\nStatus: ready-for-human\n")
    return spec


def test_cli_issues_on_a_local_tracker_reads_the_files(local, capsys):
    forge = Forge({}, ["02-greet-all"])
    assert frontier.main(["issues", str(local), "--tracker", "local", "--session", "s-me"], forge, NOW) == 0
    assert capsys.readouterr().out.splitlines() == [
        "#1 done: closed",
        "#2 taken [02-greet-all]: s-other is live (last comment 2026-11-13 11:30Z)",
        "#3 ready-for-human: needs a person; list it under Risk",
        "#5 blocked: waits on #7",
    ]


def test_cli_claim_on_a_local_decision_reads_its_claim_line(tmp_path, capsys):
    decision = tmp_path / "01-store.md"
    decision.write_text("# 01 Store\nKind: research\nStatus: claimed\nClaimed: s-l 2026-11-13T11:00:00Z\n")
    assert frontier.main(["claim", str(decision), "--tracker", "local"], Forge({}), NOW) == 0
    assert capsys.readouterr().out == "s-l\n"


def test_cli_reports_a_failed_command_and_exits_one(local, capsys):
    assert frontier.main(["issues", str(local), "--tracker", "local"], Forge({}), NOW) == 1
    assert capsys.readouterr().err == "frontier.py: no session file in this stub\n"


def test_session_is_made_once_per_clone_and_reads_the_same_from_its_worktrees(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    git = ["git", "-C", str(tmp_path), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "feature"], check=True)
    monkeypatch.chdir(tmp_path)
    assert frontier.main(["session"], now=NOW) == 0
    first = capsys.readouterr().out.strip()
    assert first.startswith("s-") and len(first) == 10
    assert frontier.main(["session"]) == 0
    assert capsys.readouterr().out.strip() == first
    assert (tmp_path / ".git" / "compost-session").read_text().strip() == first
    monkeypatch.chdir(tmp_path / "wt")
    assert frontier.main(["session"]) == 0
    assert capsys.readouterr().out.strip() == first
    monkeypatch.setenv("COMPOST_SESSION", "s-second-window")
    assert frontier.main(["session"]) == 0
    assert capsys.readouterr().out.strip() == "s-second-window"


def issue_json(identifier, state="Todo", children=(), blocked_by=(), labels=(), comments=(), **fields):
    return {
        "identifier": identifier,
        "state": state,
        "labels": list(labels),
        "children": list(children),
        "blockedBy": list(blocked_by),
        "comments": list(comments),
        **fields,
    }


# The parent's checklist as Linear stores it: a written `- [x] OLI-17` comes back as an <issue> tag.
LINEAR_CHECKLIST = (
    "## Slices\n\n"
    '- [x] <issue id="639190d9-b52d-428b-ac98-78e23846d450" label="OLI-17" '
    'href="https://linear.app/oliphant/issue/OLI-17/landed-and-reviewed" /> landed and reviewed\n'
    "- [x] #20 ticked the forge way\n"
    "- [x] OLI-21 ticked as written\n"
    "- [ ] OLI-19 waits on the rest\n\n"
    "```md\n- [x] OLI-19 quoted, not ticked\n```\n"
)


@pytest.fixture
def snapshot(tmp_path):
    started = {"body": "Started oli-12-farewell\n\ncompost-session: s-other", "createdAt": "2026-11-13T11:30:00Z"}
    children = [
        "OLI-11",
        "OLI-12",
        "OLI-13",
        "OLI-14",
        "OLI-99",
        "OLI-17",
        "OLI-18",
        "OLI-19",
        "OLI-20",
        "OLI-21",
        "OLI-22",
    ]
    data = {
        "issues": [
            issue_json("OLI-10", children=children, description=LINEAR_CHECKLIST),
            issue_json("OLI-11", state="Done"),
            issue_json("OLI-12", comments=[started]),
            issue_json("OLI-13", blocked_by=["OLI-15", "OLI-12"]),
            issue_json("OLI-14", labels=["ready-for-human"], blocked_by=["OLI-11"]),
            issue_json("OLI-15", state="Canceled"),
            issue_json("OLI-16", comments=[{"body": "Claimed by s-l", "createdAt": "2026-11-13T11:00:00Z"}]),
            issue_json("OLI-17", state="In Review", stateType="started"),
            issue_json("OLI-18", state="Shipped", stateType="completed"),
            issue_json(
                "OLI-19",
                blocked_by=["OLI-17", "OLI-18", "OLI-20", "OLI-21"],
                description="Blocked by #12\n\nBlocked by OLI-13 (the store)",
            ),
            issue_json("OLI-20"),
            issue_json("OLI-21"),
            issue_json("OLI-22", state="Won't do", stateType="canceled"),
        ]
    }
    path = tmp_path / "linear.json"
    path.write_text(json.dumps(data))
    return path


def test_cli_issues_on_linear_reads_the_snapshot_and_matches_linear_branch_names(snapshot, capsys):
    forge = Forge({}, ["josh/oli-12-farewell"])
    args = ["issues", "OLI-10", "--tracker", "linear", "--snapshot", str(snapshot), "--session", "s-me"]
    assert frontier.main(args, forge, NOW) == 0
    assert capsys.readouterr().out.splitlines() == [
        "#11 done: closed",
        "#12 taken [josh/oli-12-farewell]: s-other is live (last comment 2026-11-13 11:30Z)",
        "#13 blocked: waits on #12",
        "#14 ready-for-human: needs a person; list it under Risk",
        "#17 done: ticked on the parent",
        "#18 done: closed",
        "#19 blocked: waits on #12, #13",
        "#20 done: ticked on the parent",
        "#21 done: ticked on the parent",
        "#22 done: closed",
    ]


def test_cli_claim_on_linear_reads_the_decision_comments(snapshot, capsys):
    args = ["claim", "OLI-16", "--tracker", "linear", "--snapshot", str(snapshot)]
    assert frontier.main(args, Forge({}), NOW) == 0
    assert capsys.readouterr().out == "s-l\n"


def test_the_snapshot_the_linear_reference_gives_frontier_reads_with_its_done_blocker_counted(tmp_path, capsys):
    """Holds the documented snapshot to the code: OLI-120 is Done only in `blockers`, so OLI-12 waits on OLI-11 alone."""
    reference = (
        Path(frontier.__file__).resolve().parents[1] / "skills/setup/references/issue-tracker-linear.md"
    ).read_text()
    section = reference.split("## Reading states with `frontier.py`", 1)[1]
    path = tmp_path / "snapshot.json"
    path.write_text(section.split("```json\n", 1)[1].split("```", 1)[0])
    argv = ["issues", "OLI-10", "--tracker", "linear", "--snapshot", str(path), "--session", "s-me"]
    assert f"frontier.py {' '.join(argv[:5])} <file>" in " ".join(section.split())
    assert frontier.main(argv, Forge({}), NOW) == 0
    assert capsys.readouterr().out.splitlines() == ["#12 blocked: waits on #11"]


@pytest.mark.parametrize(
    ("args", "code", "message"),
    [
        (["OLI-77", "--tracker", "linear", "--snapshot", "SNAP"], 1, "OLI-77 is not in the Linear snapshot"),
        (["OLI-10", "--tracker", "linear"], 2, "--snapshot goes with --tracker linear"),
        (["10", "--tracker", "local", "--snapshot", "SNAP"], 2, "--snapshot goes with --tracker linear"),
        (["OLI-10", "--tracker", "linear", "--snapshot", "missing.json"], 1, "cannot read the Linear snapshot"),
    ],
    ids=["not in the snapshot", "linear with no snapshot", "a snapshot for local", "an unreadable snapshot"],
)
def test_cli_linear_reports_a_bad_snapshot_or_flags(snapshot, capsys, args, code, message):
    args = [str(snapshot) if a == "SNAP" else a for a in args]
    assert frontier.main(["issues", *args], Forge({}), NOW) == code
    assert message in capsys.readouterr().err


def plugin_root(tmp_path, manifest: str | None):
    (tmp_path / ".claude-plugin").mkdir()
    if manifest is not None:
        (tmp_path / ".claude-plugin" / "plugin.json").write_text(manifest)
    return tmp_path


def test_version_prints_the_plugins_own_version_on_one_line(tmp_path, capsys):
    root = plugin_root(tmp_path, '{"name": "compost", "version": "1.2.3"}')
    assert frontier.main(["version"], root=root) == 0
    assert capsys.readouterr().out == "1.2.3\n"


def test_version_defaults_to_the_plugin_the_script_ships_in(capsys):
    shipped = json.loads((frontier.PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    assert frontier.main(["version"]) == 0
    assert capsys.readouterr().out == f"{shipped}\n"


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        (None, "cannot read"),
        ("{not json", "cannot read"),
        ('["0.1.0"]', "cannot read"),
        ('{"name": "compost"}', "has no version"),
        ('{"version": ""}', "has no version"),
    ],
    ids=["missing", "not-json", "not-an-object", "no-version-key", "empty-version"],
)
def test_version_exits_one_with_a_reason_when_the_manifest_cannot_say(tmp_path, capsys, manifest, message):
    root = plugin_root(tmp_path, manifest)
    assert frontier.main(["version"], root=root) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err and "plugin.json" in captured.err


@pytest.mark.parametrize(
    "trailer",
    [
        "compost-session: s-1a2b 2026-11-13T11:00:00Z",
        "compost-version: 0.85.0\ncompost-session: s-1a2b 2026-11-13T11:00:00Z",
    ],
    ids=["session-only", "version-above-session"],
)
def test_a_version_line_above_the_session_tag_leaves_its_reading_unchanged(trailer):
    comment = tracker._comment(f"Started 12-greet\n\n{trailer}", None)
    assert comment.session == "s-1a2b"
    assert comment.at == datetime(2026, 11, 13, 11, tzinfo=UTC)
    tail = f"\nStarted 12-greet\n\n{trailer}\n\nReview round 1\n\n{trailer}\n"
    assert [c.session for c in tracker._local_comments(tail)] == ["s-1a2b", "s-1a2b"]


@pytest.mark.parametrize("state", ["done", "blocked", "taken", "ready-for-human", "frontier"])
@pytest.mark.parametrize("branch", [None, "josh/oli-12-wave"], ids=["no branch", "a branch"])
def test_the_stop_hook_knows_every_line_of_issues_for_a_sub_issue(monkeypatch, capsys, state, branch):
    row = frontier.Row(12, state, "why", branch)
    monkeypatch.setattr(frontier, "states", lambda *_: [row])
    monkeypatch.setattr(frontier, "open_tracker", lambda *_: SimpleNamespace(family=lambda _: None, notes=[]))
    assert frontier.main(["issues", "1", "--tracker", "github", "--session", "s"], Forge({}), NOW) == 0
    assert transcript.SUB_ISSUE.match(capsys.readouterr().out)
