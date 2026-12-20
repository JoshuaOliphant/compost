#!/usr/bin/env python3
# ABOUTME: Computes compost:implement's issue states (done, blocked, taken, frontier) and map-decision claims from the
# ABOUTME: tracker and git alone. CLI: `session`, `version`, `issues PARENT`, `claim DECISION`, reading the tracker through tracker.py.
import argparse
import json
import os
import re
import secrets
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tracker import (
    TRACKERS,
    Comment,
    Family,
    Run,
    Stage,
    Thread,
    TrackerError,
    UsageError,
    branch_for,
    branches,
    open_tracker,
    parse_time,
    run_command,
)

LEASE = timedelta(days=1)
STARTED = re.compile(r"^Started\s+`?([^`\s]+)`?", re.MULTILINE)
RESUMES = re.compile(r"^Resumes:\s*`?([^`\s]+)`?", re.MULTILINE)
CLAIMED = re.compile(r"^Claimed(?: by|:)\s+`?([^`\s]+)`?(?:\s+(\S+))?", re.MULTILINE)
PLUGIN_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Row:
    number: int
    state: str
    why: str
    branch: str | None = None


def utc(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%d %H:%M}Z"


def hold(events: list[tuple[datetime, str, str | None]]) -> tuple[str | None, str | None, datetime | None]:
    """Who holds a claim: the first claim, displaced only by a claim made after its holder had been silent a day.

    Events are (time, session, claim): a claim carries a payload (the branch, for an issue), any other tagged comment
    None and only marks its session as active. Returns the holder, its payload, and its newest activity, so a holder
    is never displaced while it keeps posting, and a session back from the dead doesn't win its claim back. A holder's
    own later claim moves its payload (a restart on a new slug).
    """
    holder, payload, seen = None, None, {}
    for when, who, claim in sorted(events, key=lambda event: event[0]):
        if claim is not None and (holder in (None, who) or when - seen[holder] >= LEASE):
            holder, payload = who, claim
        seen[who] = max(seen.get(who, when), when)
    return holder, payload, seen.get(holder) if holder else None


def activity(threads: Sequence[Thread]) -> list[tuple[datetime, str, str | None]]:
    """Every tagged comment across the parent and its sub-issues, as liveness for the session that tagged it."""
    return [(c.at, c.session, None) for thread in threads for c in thread.comments if c.session and c.at]


def own_sessions(me: str, threads: Sequence[Thread]) -> set[str]:
    """This session, plus every session it (or one it resumed) named on a `Resumes:` line."""
    own, grew = {me}, True
    while grew:
        grew = False
        for thread in threads:
            for comment in thread.comments:
                found = RESUMES.search(comment.body)
                if found and comment.session in own and found.group(1) not in own:
                    own.add(found.group(1))
                    grew = True
    return own


def starts(thread: Thread) -> list[tuple[datetime, str, str | None]]:
    """The issue's `Started <branch>` comments as claims, each by the session that tagged it."""
    return [
        (c.at, c.session, found.group(1))
        for c in thread.comments
        if c.session and c.at and (found := STARTED.search(c.body))
    ]


def states(family: Family, branches: list[str], me: str, now: datetime) -> list[Row]:
    listed = family.parent.issue.sub_issues
    closed = {key for key, thread in family.members.items() if thread.issue.state.stage is Stage.CLOSED}
    done = {sub.key for sub in listed if sub.ticked} | closed
    threads = [family.parent, *family.members.values()]
    own = own_sessions(me, threads)
    active = activity(threads)
    rows = []
    for sub in listed:
        number, thread = sub.key.number, family.members.get(sub.key)
        branch = branch_for(sub.key, branches)
        if sub.key in done:
            rows.append(Row(number, "done", "closed" if sub.key in closed else "ticked on the parent", branch))
            continue
        if thread is None:
            raise TrackerError(f"#{number} is on the parent's checklist but could not be read")
        if "ready-for-human" in thread.issue.labels:
            rows.append(Row(number, "ready-for-human", "needs a person; list it under Risk", branch))
            continue
        open_blockers = sorted(thread.issue.blocked_by - done)
        if open_blockers:
            rows.append(
                Row(number, "blocked", "waits on " + ", ".join(f"#{key.number}" for key in open_blockers), branch)
            )
            continue
        if branch is None:
            rows.append(Row(number, "frontier", "no branch yet: push one at the feature SHA and post Started"))
            continue
        holder, started, latest = hold(active + starts(thread))
        branch = started if started in branches else branch
        if holder in own:
            rows.append(Row(number, "frontier", f"your branch (claimed by {holder}): continue from its head", branch))
            continue
        if holder and latest and now - latest < LEASE:
            rows.append(Row(number, "taken", f"{holder} is live (last comment {utc(latest)})", branch))
            continue
        why = f"{holder} silent since {utc(latest)}" if holder and latest else "no live session posted Started for it"
        rows.append(Row(number, "frontier", f"claim expired ({why}): take it over from its head", branch))
    return rows


def claim_winner(comments: Sequence[Comment], now: datetime) -> str | None:
    """The session holding a map decision under `hold`'s rule, if it is still live."""
    events: list[tuple[datetime, str, str | None]] = []
    for comment in comments:
        found = CLAIMED.search(comment.body)
        when = comment.at or (parse_time(found.group(2)) if found and found.group(2) else None)
        who = found.group(1) if found else comment.session
        if when is not None and who is not None:
            events.append((when, who, "claim" if found else None))
    holder, _, latest = hold(events)
    return holder if holder and latest and now - latest < LEASE else None


def session_id(run: Run) -> str:
    """COMPOST_SESSION when set (a second session in the same clone sets its own), else this clone's id.

    The clone's id is made once and kept in its common git dir, so it outlives a compacted context and reads the
    same from the main checkout and every worktree of the clone (the run moves into a feature worktree).
    """
    if os.environ.get("COMPOST_SESSION"):
        return os.environ["COMPOST_SESSION"]
    path = Path(run(["git", "rev-parse", "--git-common-dir"]).strip()) / "compost-session"
    if not path.exists():
        path.write_text(f"s-{secrets.token_hex(4)}\n")
    return path.read_text().strip()


def plugin_version(root: Path) -> str:
    """The version in the plugin's own manifest, which comments carry as `compost-version: <version>`."""
    manifest = root / ".claude-plugin" / "plugin.json"
    try:
        version = json.loads(manifest.read_text()).get("version")
    except (OSError, ValueError, AttributeError) as error:
        raise TrackerError(f"cannot read {manifest}: {error}") from error
    if not version:
        raise TrackerError(f"{manifest} has no version")
    return version


def main(
    argv: list[str] | None = None, run: Run = run_command, now: datetime | None = None, root: Path = PLUGIN_ROOT
) -> int:
    parser = argparse.ArgumentParser(prog="frontier.py", description="compost issue states and map claims")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("session", help="print this worktree's compost session id, making it on first use")
    commands.add_parser("version", help="print this plugin's version, for the compost-version line on comments")
    issues = commands.add_parser("issues", help="every sub-issue of PARENT with its state: done, blocked, taken, ...")
    claim = commands.add_parser("claim", help="the session holding map decision DECISION's earliest live claim")
    for command in (issues, claim):
        command.add_argument("target", help="issue number, or for --tracker local the spec/decision file")
        command.add_argument("--tracker", choices=TRACKERS, required=True)
        command.add_argument(
            "--snapshot", type=Path, help="for --tracker linear: JSON the agent wrote from the connector"
        )
    issues.add_argument("--session", help="this session's id (default: `frontier.py session`)")
    args = parser.parse_args(argv)
    now = now or datetime.now(UTC)
    try:
        if args.command == "session":
            print(session_id(run))
            return 0
        if args.command == "version":
            print(plugin_version(root))
            return 0
        tracker = open_tracker(args.tracker, run, args.snapshot)
        try:
            if args.command == "issues":
                rows = states(tracker.family(args.target), branches(run), args.session or session_id(run), now)
                lines = [
                    f"#{row.number} {row.state}{f' [{row.branch}]' if row.branch else ''}: {row.why}" for row in rows
                ]
            else:
                lines = [claim_winner(tracker.thread(args.target).comments, now) or "none"]
        finally:
            for note in tracker.notes:
                print(f"frontier.py: {note}", file=sys.stderr)
        for line in lines:
            print(line)
    except UsageError as error:
        print(f"frontier.py: {error}", file=sys.stderr)
        return 2
    except TrackerError as error:
        print(f"frontier.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
