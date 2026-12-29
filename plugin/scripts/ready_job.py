#!/usr/bin/env python3
# ABOUTME: The ready check's job on GitHub: reads one pull request through the API and sets the `compost/ready` status on
# ABOUTME: its latest commit, by the rule in ready_rule.py. Runs nothing from the pull request. Stdlib only.
from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ready_rule import CONTEXT, Commit, Facts, judge

PAGE = 100
Call = Callable[..., dict | list]


def api(env: Mapping[str, str]) -> Call:
    def call(path: str, send: dict | None = None) -> dict | list:
        request = urllib.request.Request(
            f"{env['GITHUB_API_URL']}/repos/{env['GITHUB_REPOSITORY']}/{path}",
            data=json.dumps(send).encode() if send else None,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {env['GH_TOKEN']}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.load(answer)

    return call


def outside(pull: dict, repository: str) -> str | None:
    """Why this pull request gets no status, or None when it does. A fork's token can't set one."""
    # GitHub leaves out the head's repository when a fork was deleted.
    if (pull["head"]["repo"] or {}).get("full_name") != repository:
        return "it comes from a fork"
    return "a bot opened it" if pull["user"]["type"] == "Bot" else None


def commits_of(number: int, call: Call) -> list[Commit]:
    found: list[Commit] = []
    page = 1
    while True:
        listed = call(f"pulls/{number}/commits?per_page={PAGE}&page={page}")
        found += [Commit(one["sha"], tuple(parent["sha"] for parent in one["parents"])) for one in listed]
        if len(listed) < PAGE:
            return found
        page += 1


def main(env: Mapping[str, str] = os.environ, call: Call | None = None) -> int:
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    call = call or api(env)
    if why := outside(event["pull_request"], env["GITHUB_REPOSITORY"]):
        print(f"No status for this pull request: {why}.")
        return 0
    number = event["pull_request"]["number"]
    # The event is as old as the wait for a runner, so the text and the latest commit are read again.
    pull = call(f"pulls/{number}")
    assert isinstance(pull, dict)
    if pull["state"] != "open":
        print("No status for this pull request: it is closed.")
        return 0
    commits = commits_of(number, call)
    head = pull["head"]["sha"]
    verdict = judge(
        Facts(head, pull["draft"], pull["body"] or "", commits, whole=pull["commits"] == len(commits)),
    )
    call(f"statuses/{head}", {"state": verdict.state.value, "context": CONTEXT, "description": verdict.message})
    print(f"{CONTEXT} on {head[:7]}: {verdict.state.value}, {verdict.message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
