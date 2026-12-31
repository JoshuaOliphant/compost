#!/usr/bin/env python3
# ABOUTME: Counts what the ready check did in the repos that have it on, from their merged pull requests on GitHub, and says
# ABOUTME: by OLI-752's bars whether to keep it. Run it once, when 20 have merged or on the date it is due.
"""Whether the ready check stays:

    python3 scripts/ready_count.py --since 2027-01-02 [--due 2027-02-14] owner/repo ...

`--since` is the day the check was switched on. It is judged once 20 pull requests have merged, counted together across
the repos, or on the due date. With fewer than 10 merged by then the date moves one month, once: run it again with the
new date as `--due`. It stays only when at least 80% were proven at the commit that merged, and compost's review upheld at
least 3 blockers or majors for every 20. It reads GitHub through `gh` and changes nothing."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "scripts"))

from ready_rule import CONTEXT, ProofError, State, outside, parse

DUE = date(2027, 2, 14)
ENOUGH, TOO_FEW = 20, 10
PROVEN_SHARE, UPHELD_PER_20 = 0.8, 3
PAGE = 100
Get = Callable[[str], list]


@dataclass(frozen=True)
class Merged:
    """One merged pull request: whether it was proven when it merged, the blockers and majors compost's review upheld on
    it, the rounds that took, and the problems anyone else raised once it was first proven."""

    name: str
    proven: bool
    upheld: int = 0
    rounds: int = 0
    raised_later: int = 0


def gh(path: str) -> list:
    ran = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True)
    return json.loads(ran.stdout)


def pages(get: Get, path: str) -> list[dict]:
    found, page = [], 1
    while True:
        listed = get(f"repos/{path}{'&' if '?' in path else '?'}per_page={PAGE}&page={page}")
        found += listed
        if len(listed) < PAGE:
            return found
        page += 1


def ours(pull: dict, repo: str, since: str) -> bool:
    """Whether the check judged this pull request: it merged since the check was on, and gets a status."""
    return (pull["merged_at"] or "") >= since and not outside(pull, repo)


def statuses(get: Get, repo: str, commit: str, until: str) -> list[tuple[str, str]]:
    """When the check set each status on `commit` up to `until`, and which, oldest first."""
    # GitHub lists the newest first and stamps whole seconds, so its order is the only one two in a second have.
    newest_first = pages(get, f"{repo}/commits/{commit}/statuses")
    return [
        (one["created_at"], one["state"])
        for one in reversed(newest_first)
        if one["context"] == CONTEXT and one["created_at"] <= until
    ]


def author(held: dict) -> str:
    # GitHub leaves out the author when an account was deleted.
    return (held["user"] or {}).get("login", "")


def read(get: Get, repo: str, pull: dict) -> Merged:
    number, merged_at = pull["number"], pull["merged_at"]
    at_merge = statuses(get, repo, pull["head"]["sha"], merged_at)
    pushed = [one["sha"] for one in pages(get, f"{repo}/pulls/{number}/commits")]
    proven = [
        at
        for sha in pushed
        for at, state in statuses(get, repo, sha, merged_at)
        if state == State.PROVEN
    ]
    comments = pages(get, f"{repo}/pulls/{number}/comments") if proven else []
    raised = [
        one
        for one in comments
        if not one.get("in_reply_to_id")
        and author(one) != author(pull)
        and one["created_at"] > min(proven)
    ]
    try:
        proof = parse(pull["body"] or "")
    except ProofError:
        proof = None
    rounds = proof.rounds if proof else ()
    return Merged(
        name=f"{repo}#{number}",
        proven=bool(at_merge) and at_merge[-1][1] == State.PROVEN,
        upheld=sum(
            one.severity != "minor" and one.outcome != "refuted"
            for held in rounds
            for one in held.findings
        ),
        rounds=len(rounds),
        raised_later=len(raised),
    )


def verdict(found: list[Merged], today: date, due: date) -> str:
    count = len(found)
    if count < ENOUGH and today < due:
        return f"Not due yet: {count} of {ENOUGH} have merged, and the date is {due}."
    if count < TOO_FEW and due <= DUE:
        return f"Too few to judge: only {count} have merged. Move the date one month, once."
    proven, upheld = sum(one.proven for one in found), sum(one.upheld for one in found)
    kept = count > 0 and proven / count >= PROVEN_SHARE and upheld * 20 / count >= UPHELD_PER_20
    return (
        "Keep it: both bars are met."
        if kept
        else "Remove it: open a pull request that takes the check out."
    )


def report(found: list[Merged], today: date, due: date) -> str:
    count = len(found)
    lines = [
        f"{one.name}: {'proven' if one.proven else 'not proven'}, {one.upheld} upheld in {one.rounds} rounds, "
        f"{one.raised_later} raised later"
        for one in found
    ]
    totals = (
        f"{count} merged, {sum(one.proven for one in found)} proven at the commit that merged. Compost's review upheld "
        f"{sum(one.upheld for one in found)} blockers and majors in {sum(one.rounds for one in found)} rounds. Others "
        f"raised {sum(one.raised_later for one in found)} problems after the proof."
    )
    return "\n".join([*lines, totals, verdict(found, today, due)])


def main(argv: list[str] | None = None, get: Get = gh, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("repos", nargs="+")
    parser.add_argument("--since", type=date.fromisoformat, required=True)
    parser.add_argument("--due", type=date.fromisoformat, default=DUE)
    args = parser.parse_args(argv)
    since = args.since.isoformat()
    found = [
        read(get, repo, pull)
        for repo in args.repos
        for pull in pages(get, f"{repo}/pulls?state=closed")
        if ours(pull, repo, since)
    ]
    print(report(found, today or datetime.now(UTC).date(), args.due))
    return 0


if __name__ == "__main__":
    sys.exit(main())
