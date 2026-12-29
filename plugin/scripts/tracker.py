#!/usr/bin/env python3
# ABOUTME: Reads issues from compost's trackers (GitHub, GitLab, Linear from a snapshot, local files) into one model,
# ABOUTME: deciding once per tracker what closed, sub-issue, blocker, and parent mean; frontier and sift read through it.
import json
import os
import re
import secrets
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Literal, Protocol

from gate_record import unfenced

Run = Callable[[list[str]], str]

_TRAILER = re.compile(r"^compost-session:\s*(\S+)(?:\s+(\S+))?\s*$", re.MULTILINE)
_TICK = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s+\[?#?(\d+)\b", re.MULTILINE)
_BLOCKED_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**Blocked by\**:?\**\s*(.*)$", re.MULTILINE | re.IGNORECASE)
_SECTION = re.compile(r"^##\s+(.*)$", re.MULTILINE)
_MENTION = re.compile(r'<issue\b[^>]*?\blabel="([^"]+)"[^>]*>')
_ITEM_ID = re.compile(r"\s*[*_`\[]*([A-Z][A-Z0-9]*-\d+)[*_`\]]*\s*(?:$|[:(\u2013\u2014-]|\.(?:\s|$))")
_BULLET = r"^\s*(?:[-*+]|\d+[.)])\s+"
_STATUS = re.compile(r"^Status:\s*(\S+)", re.MULTILINE)
_REPO_PATH = re.compile(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$")
_PART_OF = re.compile(r"^\s*Part of #(\d+)", re.MULTILINE)
_PLACEHOLDER = "{owner}/{repo}"
_CLOSED_STATES = {"done", "canceled", "cancelled", "duplicate"}
_CLOSED_TYPES = {"completed", "canceled"}
_TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}


class TrackerError(Exception):
    pass


class UsageError(TrackerError):
    """The command was asked for something no reading can answer: a wrong flag pairing, or an unsupported operation."""


@dataclass(frozen=True, order=True)
class Key:
    number: int
    team: str | None = None

    def __str__(self) -> str:
        return f"{self.team}-{self.number}" if self.team else f"#{self.number}"


class Stage(Enum):
    BACKLOG = "backlog"
    ACTIVE = "active"
    CLOSED = "closed"


@dataclass(frozen=True)
class State:
    stage: Stage
    name: str


@dataclass(frozen=True)
class SubIssue:
    key: Key
    ticked: bool


@dataclass(frozen=True)
class Issue:
    key: Key
    title: str
    state: State
    labels: tuple[str, ...]
    filed: datetime | None
    outsider: str | None
    parent: Key | None
    sub_issues: tuple[SubIssue, ...]
    blocked_by: frozenset[Key]
    sub_issues_elsewhere: tuple[str, ...] = ()


@dataclass(frozen=True)
class Comment:
    body: str
    at: datetime | None
    session: str | None


@dataclass(frozen=True)
class Thread:
    issue: Issue
    comments: tuple[Comment, ...]


@dataclass(frozen=True)
class Family:
    """A parent, and every sub-issue it lists that could be read, plus each blocker of theirs that is not a sub-issue."""

    parent: Thread
    members: Mapping[Key, Thread]


@dataclass(frozen=True)
class Backlog:
    """Every open issue a tracker lists, when each was filed, and what is known of the blockers they name.

    `held` is every issue the tracker's answer holds, rows or not. A complete backlog lists every open issue, so a
    blocker it lacks is closed; a snapshot's is not, so one it lacks is unknown.
    """

    issues: tuple[Issue, ...]
    filed: Mapping[Key, datetime]
    held: frozenset[Key]
    closed: frozenset[Key]
    complete: bool

    def blocker(self, key: Key) -> Literal["open", "closed", "unknown"]:
        if key in self.closed:
            return "closed"
        if key in self.held:
            return "open"
        return "closed" if self.complete else "unknown"


class Tracker(Protocol):
    notes: tuple[str, ...]

    def family(self, target: str) -> Family: ...

    def thread(self, target: str) -> Thread: ...

    def backlog(self) -> Backlog: ...


def parse_time(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def run_command(args: list[str]) -> str:
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", "") or str(error)
        raise TrackerError(f"{' '.join(args[:3])} failed: {detail.strip()}") from error


def session_id(run: Run) -> str:
    """COMPOST_SESSION when set (a second session in the same clone sets its own), else this clone's id.

    The clone's id is made once and kept in its common git dir, so it outlives a compacted context and reads the
    same from the main checkout and every worktree of the clone (the run moves into a feature worktree).
    """
    if found := known_session(run):
        return found
    session_file(run).write_text(f"s-{secrets.token_hex(4)}\n")
    return session_file(run).read_text().strip()


def known_session(run: Run) -> str | None:
    """`session_id` without making one: None while the clone has no id."""
    if os.environ.get("COMPOST_SESSION"):
        return os.environ["COMPOST_SESSION"]
    path = session_file(run)
    return path.read_text().strip() if path.is_file() else None


def session_file(run: Run) -> Path:
    return Path(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()) / "compost-session"


def branches(run: Run) -> list[str]:
    out = run(["git", "ls-remote", "--heads", "origin"])
    return [line.split("refs/heads/", 1)[1] for line in out.splitlines() if "refs/heads/" in line]


def branch_for(key: Key, branches: list[str]) -> str | None:
    """The branch named `<number>-*`; a second session may have picked another slug, so match by prefix.

    A Linear key's own branch names count too: `oli-17-slug`, optionally under a `user/` prefix.
    """
    own = rf"0*{key.number}-.+"
    pattern = rf"(?:[^/]+/)?{re.escape(key.team.lower())}-{own}|{own}" if key.team else own
    matches = sorted(name for name in branches if re.fullmatch(pattern, name))
    return matches[0] if matches else None


def _backlog(issues: list[Issue], held: frozenset[Key], closed: frozenset[Key], complete: bool) -> Backlog:
    filed = {}
    for issue in issues:
        if issue.filed is None:
            raise TrackerError(f"{issue.key} has no readable day it was filed, so the backlog cannot be put in order")
        filed[issue.key] = issue.filed
    return Backlog(tuple(issues), filed, held, closed, complete)


def _unsupported(name: str) -> UsageError:
    return UsageError(f"the {name} tracker is not supported yet: a backlog is read from Linear (a snapshot) and GitHub")


def _comment(body: str, at: datetime | None) -> Comment:
    """A comment with the session its trailer names; a local comment's time is the one its trailer carries."""
    found = _TRAILER.search(body)
    if at is None and found and found.group(2):
        at = parse_time(found.group(2))
    return Comment(body, at, found.group(1) if found else None)


def _ticks(body: str) -> dict[int, bool]:
    """A checklist: each listed issue and whether its box is ticked."""
    return {int(number): box != " " for box, number in _TICK.findall(body)}


def _blockers(body: str) -> set[int]:
    """Issue numbers on "Blocked by" lines, and the bullets under a "## Blocked by" section."""
    found: set[int] = set()
    for line in _BLOCKED_LINE.findall(body):
        rest = line.strip()
        if "#" in rest:
            found |= {int(n) for n in re.findall(r"#(\d+)", rest)}
        elif re.fullmatch(r"[\d,\s]+", rest):
            found |= {int(n) for n in re.findall(r"\d+", rest)}
    for text in _blocked_sections(body):
        found |= {int(n) for n in re.findall(_BULLET + r"#?(\d+)", text, re.MULTILINE)}
    return found


def _linear_blockers(description: str) -> set[str]:
    """Linear identifiers such as OLI-12 that a description names as blockers: the items of a "Blocked by" line and of
    the bullets under a "## Blocked by" section. Linear's own `<issue label="OLI-12">` mention reads as its label. An
    item names an issue only when it starts with the identifier and at most a title follows (`OLI-5`, `**OLI-5**: export`,
    `[OLI-5](url)`, `OLI-5 (why)`), so `UTF-8 fix` or `ISO-8601 parsing` names nothing."""
    text = _MENTION.sub(r"\1", description)
    lines = _BLOCKED_LINE.findall(text)
    for section in _blocked_sections(text):
        lines += re.findall(_BULLET + r"(.*)$", section, re.MULTILINE)
    items = (item for line in lines for item in re.split(r",|;|\band\b", line))
    return {found.group(1) for found in map(_ITEM_ID.match, items) if found}


def _blocked_sections(body: str) -> list[str]:
    """The text of each "## Blocked by" section."""
    sections = _SECTION.split(body)
    return [
        text
        for title, text in zip(sections[1::2], sections[2::2], strict=True)
        if title.strip().lower() == "blocked by"
    ]


def _stated_parent(body: str) -> int | None:
    """The parent a body names where native sub-issues are off: a `Part of #n` line, or a `## Parent` section."""
    found = _PART_OF.search(body)
    if found:
        return int(found.group(1))
    sections = _SECTION.split(body)
    for title, text in zip(sections[1::2], sections[2::2], strict=True):
        if title.strip().lower() == "parent" and (found := re.search(r"#(\d+)", text)):
            return int(found.group(1))
    return None


@dataclass(frozen=True)
class _Text:
    """What a Markdown issue body says, read with fenced code left out."""

    sub_issues: tuple[SubIssue, ...]
    blocked_by: frozenset[Key]
    parent: Key | None

    @classmethod
    def read(cls, body: str, native: tuple[int, ...] = ()) -> "_Text":
        text = unfenced(body)
        listed = _ticks(text)
        sub_issues = [SubIssue(Key(n), ticked) for n, ticked in listed.items()]
        sub_issues += [SubIssue(Key(n), False) for n in native if n not in listed]
        stated = _stated_parent(text)
        return cls(tuple(sub_issues), frozenset(Key(n) for n in _blockers(text)), Key(stated) if stated else None)


def _family(parent: Thread, lookup: Callable[[Key], Thread | None]) -> Family:
    listed = [sub.key for sub in parent.issue.sub_issues]
    members = {key: thread for key in listed if (thread := lookup(key)) is not None}
    off_list = {key for thread in members.values() for key in thread.issue.blocked_by} - set(listed)
    members |= {key: thread for key in sorted(off_list) if (thread := lookup(key)) is not None}
    return Family(parent, members)


def _pages(text: str) -> list[dict]:
    """A paginated listing, whether the CLI printed one merged array or one array per page."""
    decoder, items, at, text = json.JSONDecoder(), [], 0, text.strip()
    while at < len(text):
        page, at = decoder.raw_decode(text, at)
        items += page
        while at < len(text) and text[at].isspace():
            at += 1
    return items


def repo_of(url: str) -> str | None:
    found = _REPO_PATH.search(url.strip())
    return f"{found.group(1)}/{found.group(2)}" if found else None


def remotes_of(run: Run) -> dict[str, str]:
    """Each remote's fetch address, by its name."""
    remotes: dict[str, str] = {}
    for name, url, *_ in (line.split() for line in run(["git", "remote", "-v"]).splitlines() if line.strip()):
        remotes.setdefault(name, url)
    return remotes


def _github_repo(run: Run) -> tuple[str, str | None]:
    """The repo to read, and a note when gh would read another one.

    gh fills {owner}/{repo} from the first remote that exists of upstream, github, origin, and yields only
    to GH_REPO, so in a fork it names the parent. The GitHub tracker reads origin's repo by name instead, and says so
    when an upstream or github remote would have won, because the agent's own gh calls need GH_REPO pinned too.
    """
    if os.environ.get("GH_REPO"):
        return _PLACEHOLDER, None
    remotes = remotes_of(run)
    origin = repo_of(remotes.get("origin", ""))
    if origin is None:
        return _PLACEHOLDER, None
    name = next((name for name in ("upstream", "github") if name in remotes), None)
    other = repo_of(remotes.get(name, "")) if name else None
    if other and other.lower() != origin.lower():
        return origin, (
            f"gh's {_PLACEHOLDER} reads the `{name}` remote ({other}) here, not origin ({origin}): "
            f"prefix every gh call with GH_REPO={origin}"
        )
    return origin, None


def _number(target: str) -> int:
    return int(target.lstrip("#"))


class _GitHub:
    notes: tuple[str, ...]

    def __init__(self, run: Run):
        self.run = run
        self.repo, note = _github_repo(run)
        self.notes = (note,) if note else ()

    def thread(self, target: str) -> Thread:
        return self._read(_number(target))

    def family(self, target: str) -> Family:
        return _family(self.thread(target), lambda key: self._read(key.number))

    def backlog(self) -> Backlog:
        """Every open issue of the repo. Pull requests get no row, though the issues endpoint lists them too.

        A parent is GitHub's own sub-issue link, else a task list on another open issue, else the body's own.
        """
        listed = _pages(self.run(["gh", "api", "--paginate", f"repos/{self.repo}/issues?state=open&per_page=100"]))
        raws = [raw for raw in listed if "pull_request" not in raw]
        listed_under: dict[int, int] = {}
        for raw in raws:
            for child in _ticks(unfenced(raw.get("body") or "")):
                listed_under.setdefault(child, raw["number"])
        issues = [self._issue(raw, listed_under.get(raw["number"])) for raw in raws]
        return _backlog(issues, frozenset(Key(raw["number"]) for raw in listed), frozenset(), complete=True)

    def _read(self, number: int) -> Thread:
        path = f"repos/{self.repo}/issues/{number}"
        issue = self._issue(json.loads(self.run(["gh", "api", path])))
        lines = self.run(["gh", "api", "--paginate", f"{path}/comments", "--jq", ".[] | {body, created_at}"])
        comments = [json.loads(line) for line in lines.splitlines() if line.strip()]
        return Thread(issue, tuple(_comment(c["body"] or "", parse_time(c["created_at"])) for c in comments))

    def _issue(self, raw: dict, listed_under: int | None = None) -> Issue:
        number = raw["number"]
        native: list[int] = []
        elsewhere: list[str] = []
        if (raw.get("sub_issues_summary") or {}).get("total"):
            path = f"repos/{self.repo}/issues/{number}/sub_issues"
            for sub in _pages(self.run(["gh", "api", "--paginate", path])):
                if sub.get("repository_url") == raw.get("repository_url"):
                    native.append(sub["number"])
                else:
                    repo = (sub.get("repository_url") or "").removeprefix("https://api.github.com/repos/")
                    elsewhere.append(f"{repo}#{sub['number']}")
                    self.notes += (f"#{number}'s sub-issue {repo}#{sub['number']} is in another repo; it is left out",)
        text = _Text.read(raw.get("body") or "", tuple(native))
        linked = re.search(r"/issues/(\d+)$", raw.get("parent_issue_url") or "")
        parent = int(linked.group(1)) if linked else listed_under
        association = raw.get("author_association") or "NONE"
        return Issue(
            Key(number),
            raw.get("title") or "",
            State(Stage.CLOSED, "closed") if raw["state"] == "closed" else State(Stage.BACKLOG, "open"),
            tuple(label["name"] for label in raw.get("labels") or []),
            parse_time(raw.get("created_at") or ""),
            None if association in _TRUSTED else association.lower(),
            Key(parent) if parent else text.parent,
            text.sub_issues,
            text.blocked_by,
            tuple(elsewhere),
        )


class _GitLab:
    notes: tuple[str, ...] = ()

    def __init__(self, run: Run):
        self.run = run

    def thread(self, target: str) -> Thread:
        return self._read(_number(target))

    def family(self, target: str) -> Family:
        return _family(self.thread(target), lambda key: self._read(key.number))

    def backlog(self) -> Backlog:
        raise _unsupported("gitlab")

    def _read(self, number: int) -> Thread:
        path = f"projects/:fullpath/issues/{number}"
        raw = json.loads(self.run(["glab", "api", path]))
        notes = _pages(self.run(["glab", "api", "--paginate", f"{path}/notes?sort=asc"]))
        text = _Text.read(raw.get("description") or "")
        issue = Issue(
            Key(number),
            raw.get("title") or "",
            State(Stage.CLOSED, "closed") if raw["state"] == "closed" else State(Stage.BACKLOG, "opened"),
            tuple(raw.get("labels", [])),
            parse_time(raw.get("created_at") or ""),
            None,
            text.parent,
            text.sub_issues,
            text.blocked_by,
        )
        comments = tuple(_comment(n["body"], parse_time(n["created_at"])) for n in notes if not n.get("system"))
        return Thread(issue, comments)


def _linear_key(identifier: str) -> Key:
    """`OLI-17` is issue 17 of team OLI: the number after the last dash."""
    found = re.fullmatch(r"(.+)-(\d+)", identifier)
    if not found:
        raise TrackerError(f"{identifier!r} is not a Linear identifier like OLI-17")
    return Key(int(found.group(2)), found.group(1))


def _linear_closed(raw: dict) -> bool:
    return (raw.get("stateType") or "").lower() in _CLOSED_TYPES or (raw.get("state") or "").lower() in _CLOSED_STATES


def _linear_state(raw: dict) -> State:
    kind, name = (raw.get("stateType") or "").lower(), raw.get("state") or ""
    if _linear_closed(raw):
        return State(Stage.CLOSED, name or kind)
    in_backlog = kind == "backlog" if kind else name.lower() == "backlog"
    return State(Stage.BACKLOG if in_backlog else Stage.ACTIVE, name or kind or "unknown")


def _linear_ticked(description: str, team: str) -> set[int]:
    """Sub-issues ticked on a parent's checklist, as `#17`, `OLI-17`, or the `<issue label="OLI-17" .../>` tag Linear
    stores a written `OLI-17` as."""
    ticked = re.compile(rf"^\s*[-*]\s+\[[xX]\]\s+(?:#(\d+)|{re.escape(team)}-(\d+)\b)", re.MULTILINE)
    return {int(next(n for n in groups if n)) for groups in ticked.findall(_MENTION.sub(r"\1", unfenced(description)))}


class _Linear:
    """A JSON snapshot of the Linear connector's answers: the connector is MCP only, so a script cannot call it.

    The agent writes `{"issues": [...], "blockers": [{"identifier", "state", "stateType"}]}`, the shape the setup
    reference for Linear documents. `blockers` holds blockers `issues` lacks, for their state alone.
    """

    notes: tuple[str, ...] = ()

    def __init__(self, path: Path):
        self.path = path
        try:
            snapshot = json.loads(path.read_text())
            self.issues = {raw["identifier"]: raw for raw in snapshot["issues"]}
            self.raw = {raw["identifier"]: raw for raw in snapshot.get("blockers") or []} | self.issues
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise TrackerError(f"cannot read the Linear snapshot {path}: {error}") from error

    def thread(self, target: str) -> Thread:
        if target not in self.issues:
            raise TrackerError(f"{target} is not in the Linear snapshot {self.path}")
        return self._read(target)

    def family(self, target: str) -> Family:
        known = {_linear_key(identifier): identifier for identifier in self.raw}
        return _family(self.thread(target), lambda key: self._read(known[key]) if key in known else None)

    def backlog(self) -> Backlog:
        """Every open issue in `issues`. Its sub-issues are each child it names, in the snapshot or not, and each issue
        naming it as their `parent`."""
        issues = []
        for identifier, raw in self.issues.items():
            if _linear_closed(raw):
                continue
            naming = [other for other, found in self.issues.items() if found.get("parent") == identifier]
            children = dict.fromkeys([*(raw.get("children") or []), *naming])
            sub_issues = tuple(SubIssue(_linear_key(child), False) for child in children)
            issues.append(replace(self._read(identifier).issue, sub_issues=sub_issues))
        closed = frozenset(_linear_key(identifier) for identifier, raw in self.raw.items() if _linear_closed(raw))
        return _backlog(issues, frozenset(map(_linear_key, self.raw)), closed, complete=False)

    def _read(self, identifier: str) -> Thread:
        raw, key = self.raw[identifier], _linear_key(identifier)
        ticked = _linear_ticked(raw.get("description") or "", str(key.team))
        description = unfenced(raw.get("description") or "")
        children = [_linear_key(child) for child in raw.get("children") or [] if child in self.issues]
        issue = Issue(
            key,
            raw.get("title") or "",
            _linear_state(raw),
            tuple(raw.get("labels") or []),
            parse_time(raw.get("createdAt") or ""),
            None,
            _linear_key(raw["parent"]) if raw.get("parent") else None,
            tuple(SubIssue(child, child.number in ticked) for child in children),
            frozenset(_linear_key(blocker) for blocker in raw.get("blockedBy") or [])
            | {Key(n, key.team) for n in _blockers(description)}
            | {_linear_key(identifier) for identifier in _linear_blockers(description)},
        )
        comments = tuple(_comment(c["body"], parse_time(c.get("createdAt") or "")) for c in raw.get("comments") or [])
        return Thread(issue, comments)


class _Local:
    """Issue files: a spec's `issues/NN-slug.md`, each with a `Status:` line and comments under `## Comments`."""

    notes: tuple[str, ...] = ()

    def thread(self, target: str) -> Thread:
        """A local decision's own `Claimed:` line sits in its file, so the file's head comes first, as a comment."""
        thread, head = _read_local(Path(target))
        return Thread(thread.issue, (_comment(head, None), *thread.comments))

    def backlog(self) -> Backlog:
        raise _unsupported("local")

    def family(self, target: str) -> Family:
        spec = Path(target)
        files = {
            thread.issue.key: thread for thread, _ in map(_read_local, sorted((spec.parent / "issues").glob("*.md")))
        }
        return _family(_read_local(spec)[0], files.get)


def _read_local(path: Path) -> tuple[Thread, str]:
    head, _, tail = path.read_text().partition("\n## Comments")
    status = _STATUS.search(head)
    found = re.match(r"\d+", path.name)
    text = _Text.read(head)
    issue = Issue(
        Key(int(found.group()) if found else 0),
        head.splitlines()[0].lstrip("# ") if head else "",
        State(
            Stage.CLOSED if status and status.group(1) == "closed" else Stage.BACKLOG, status.group(1) if status else ""
        ),
        (status.group(1),) if status else (),
        None,
        None,
        text.parent,
        text.sub_issues,
        text.blocked_by,
    )
    return Thread(issue, _local_comments(tail)), head


def _local_comments(tail: str) -> tuple[Comment, ...]:
    """Local comments are blocks under `## Comments`; each that ends in a trailer is one comment."""
    comments, block = [], []
    for line in tail.splitlines():
        block.append(line)
        if _TRAILER.match(line):
            comments.append(_comment("\n".join(block), None))
            block = []
    return tuple(comments)


_READ_DIRECTLY: dict[str, Callable[[Run], Tracker]] = {
    "github": _GitHub,
    "gitlab": _GitLab,
    "local": lambda _: _Local(),
}
TRACKERS = tuple(sorted([*_READ_DIRECTLY, "linear"]))


def open_tracker(name: str, run: Run, snapshot: Path | None) -> Tracker:
    """The tracker `--tracker` names; a snapshot goes with Linear alone, and Linear cannot be read without one."""
    if (name == "linear") != (snapshot is not None):
        raise UsageError("--snapshot goes with --tracker linear, and --tracker linear needs it")
    return _Linear(snapshot) if snapshot is not None else _READ_DIRECTLY[name](run)
