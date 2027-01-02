# ABOUTME: What makes a pull request proven, in one place: the proof block verify and review leave in its text, and the
# ABOUTME: rule that compares the block with the pull request's commits. The job, finish and the count all call it.
from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from enum import Enum

from casetools.at_commit import FULL_SHA
from gate_record import prose_lines

CONTEXT = "compost/ready"
FORMAT = 1
OPENS, CLOSES = "<!-- compost-proof", "<!-- /compost-proof -->"
TITLE, VERIFIED, REVIEWED, FOLLOWED = "**Proof**", "- Verify passed on ", "- Review round ", "- After the review, "
OURS = (TITLE, VERIFIED, REVIEWED, FOLLOWED, CLOSES)
BLOCK = re.compile(r"<!-- compost-proof (\d+) (\{.*\}) -->\s*")
FINDING_ID = re.compile(r"[\w.-]{1,20}")
AXES = ("Standards", "Spec")
COMPLETED, NO_SPEC, FAILED = "completed", "skipped: no spec found", "failed: "
AXIS_WORDS = f'{{}} must be "{COMPLETED}", "{FAILED}<why>", or for Spec "{NO_SPEC}"'
SEVERITIES = ("blocker", "major", "minor")
OUTCOMES = ("fixed", "refuted", "parked", "open")
PATHS = ("workflow", "by hand")


class Kind(str, Enum):
    """Why a commit after the reviewed one needs no review of its own."""

    MERGE = "merge"
    VERSION = "version"
    FIX = "fix"


class State(str, Enum):
    """The states of a GitHub commit status that the ready check sets."""

    PROVEN = "success"
    WAITING = "pending"
    MISSING = "failure"


class ProofError(ValueError):
    """A record or a proof block that doesn't hold what it must."""


class NewerBlock(ProofError):
    """A proof block written by a later compost than this one."""


@dataclass(frozen=True)
class Verify:
    commit: str
    gates: str
    ac: str
    rung: str


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    outcome: str
    commits: tuple[str, ...] = ()

    @property
    def blocks(self) -> bool:
        """Whether this finding alone keeps a pull request from being proven. A parked one is real and not fixed."""
        return self.severity != "minor" and self.outcome in ("parked", "open")


@dataclass(frozen=True)
class Round:
    """One review round: what it read, which is what `head` has and `base` lacks, and what it found. `time` is when it
    was recorded, `first` when it was the first time, and `comment` links what it said."""

    base: str
    head: str
    round: int
    path: str
    axes: dict[str, str]
    built_in: str
    comment: str
    time: str
    first: str
    findings: tuple[Finding, ...] = ()

    @property
    def failed(self) -> list[str]:
        return [axis for axis in AXES if self.axes[axis].startswith(FAILED)]

    @property
    def name(self) -> tuple[str, str, int, str]:
        """What stays the same when a round is recorded again."""
        return self.base, self.head, self.round, self.comment

    @property
    def blocking(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.blocks]


@dataclass(frozen=True)
class After:
    """A commit no round read, and why it needs no review of its own."""

    commit: str
    kind: Kind
    finding: str = ""


@dataclass(frozen=True)
class Proof:
    """`rounds` is in the order they were first recorded."""

    verify: Verify | None = None
    rounds: tuple[Round, ...] = ()
    after: tuple[After, ...] = ()

    @property
    def complete(self) -> list[Round]:
        return [one for one in self.rounds if not one.failed]


@dataclass(frozen=True)
class Commit:
    sha: str
    parents: tuple[str, ...]


@dataclass(frozen=True)
class Facts:
    """A pull request as the rule sees it: its commits oldest first, `whole` False when some could not be listed."""

    head: str
    draft: bool
    body: str
    commits: list[Commit] = field(default_factory=list)
    whole: bool = True


@dataclass(frozen=True)
class Verdict:
    state: State
    message: str


def need(holds: bool, problem: str) -> None:
    if not holds:
        raise ProofError(problem)


def mapping(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise ProofError(f"{name} must be an object")
    return value


def sha(data: dict, name: str) -> str:
    value = data.get(name)
    need(isinstance(value, str) and bool(FULL_SHA.fullmatch(value)), f"{name} must be a full commit SHA")
    return str(value)


def text(data: dict, name: str) -> str:
    value = data.get(name)
    need(isinstance(value, str) and bool(value.strip()), f"{name} must be text")
    return str(value)


def items(data: dict, name: str) -> list[dict]:
    value = data.get(name, [])
    need(isinstance(value, list) and all(isinstance(item, dict) for item in value), f"{name} must be a list of objects")
    return value


def read_verify(record: object) -> Verify:
    data = mapping(record, "verify")
    return Verify(sha(data, "commit"), text(data, "gates"), text(data, "ac"), text(data, "rung"))


def read_finding(data: dict) -> Finding:
    name, severity, outcome = data.get("id"), data.get("severity"), data.get("outcome")
    need(isinstance(name, str) and bool(FINDING_ID.fullmatch(name)), "a finding's id must be a short name or number")
    need(severity in SEVERITIES, f"finding {name}: severity must be one of {', '.join(SEVERITIES)}")
    need(outcome in OUTCOMES, f"finding {name}: outcome must be one of {', '.join(OUTCOMES)}")
    commits = data.get("commits", [])
    need(isinstance(commits, list), f"finding {name}: commits must be a list")
    need(outcome != "fixed" or bool(commits), f"finding {name}: a fixed one must name the commits that fixed it")
    return Finding(str(name), str(severity), str(outcome), tuple(sha({"commit": one}, "commit") for one in commits))


def read_round(record: object) -> Round:
    data = mapping(record, "a review round")
    axes = mapping(data.get("axes"), "axes")
    need(set(axes) == set(AXES), f"axes must name {' and '.join(AXES)}")
    for axis, status in axes.items():
        failed = isinstance(status, str) and status.startswith(FAILED) and status != FAILED
        need(failed or status == COMPLETED or (axis, status) == ("Spec", NO_SPEC), AXIS_WORDS.format(axis))
    count = data.get("round")
    if type(count) is not int or count < 1:
        raise ProofError("round must be a number from 1 up")
    need(data.get("path") in PATHS, f"path must be one of {', '.join(PATHS)}")
    findings = tuple(read_finding(item) for item in items(data, "findings"))
    need(len({finding.id for finding in findings}) == len(findings), "two findings share an id")
    return Round(
        base=sha(data, "base"),
        head=sha(data, "head"),
        round=count,
        path=str(data["path"]),
        axes=axes,
        built_in=text(data, "built_in"),
        comment=text(data, "comment"),
        time=moment(data, "time"),
        first=moment(data, "first") if "first" in data else moment(data, "time"),
        findings=findings,
    )


def moment(data: dict, name: str) -> str:
    value = text(data, name)
    try:
        aware = datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        aware = False
    need(aware, f"{name} must be a date and time with its offset")
    return value


def read_after(data: dict, rounds: tuple[Round, ...]) -> After:
    kinds = [known.value for known in Kind]
    need(data.get("kind") in kinds, f"a later commit's kind must be one of {', '.join(kinds)}")
    commit, kind = sha(data, "commit"), Kind(data["kind"])
    if kind != Kind.FIX:
        return After(commit, kind)
    named = [one for held in rounds for one in held.findings if one.id == data.get("finding")]
    need(
        any(one.outcome == "fixed" and commit in one.commits for one in named),
        "a fix must be one that a fixed finding names",
    )
    return After(commit, kind, named[0].id)


def read_proof(record: object) -> Proof:
    data = mapping(record, "the proof")
    verify, rounds = data.get("verify"), gathered(read_round(item) for item in items(data, "rounds"))
    return Proof(
        verify and read_verify(verify), rounds, tuple(read_after(item, rounds) for item in items(data, "after"))
    )


def gathered(records: Iterable[Round]) -> tuple[Round, ...]:
    """Each round once, in the order they were first recorded. One recorded again keeps the findings the later record
    leaves out, and takes its word on the others."""
    rounds: dict[tuple, Round] = {}
    for now in sorted(records, key=lambda one: datetime.fromisoformat(one.time)):
        before = rounds.get(now.name, now)
        named = {finding.id for finding in now.findings}
        kept = tuple(finding for finding in before.findings if finding.id not in named)
        first = min(before.first, now.first, key=datetime.fromisoformat)
        rounds[now.name] = replace(now, first=first, findings=kept + now.findings)
    return tuple(sorted(rounds.values(), key=lambda one: datetime.fromisoformat(one.first)))


def openings(body: str) -> list[int]:
    """The lines of `body` that open a proof block, as indexes. One shown as an example inside a code fence is none."""
    return [at for at, (line, prose) in enumerate(prose_lines(body)) if prose and line.startswith(OPENS)]


def parse(body: str) -> Proof | None:
    """The proof in a pull request's text, or None when it holds no block. Raises ProofError for one that can't be read."""
    found = openings(body)
    if not found:
        return None
    need(len(found) == 1, "there is more than one proof block")
    block = BLOCK.fullmatch(prose_lines(body)[found[0]][0])
    if block and int(block.group(1)) > FORMAT:
        raise NewerBlock("the proof block is in a newer format")
    try:
        data = json.loads(block.group(2)) if block else None
    except (ValueError, RecursionError):
        data = None
    return read_proof(data)


def put(body: str, proof: Proof) -> str:
    """`body` with `proof` where its proof block was, or at the end when it had none. Nothing else changes."""
    lines = [line for line, _ in prose_lines(body)]
    found = openings(body)
    for start in reversed(found):
        end = block_end(lines, start)
        lines[start:end] = [line for line in lines[start + 1 : end] if line.strip() and not line.startswith(OURS)]
    if found:
        lines.insert(found[0], block_text(proof))
    else:
        rest = "".join(lines)
        lines += ["" if not rest or rest.endswith("\n") else "\n", "\n" if rest else "", block_text(proof)]
    written = "".join(lines)
    need(bool(openings(written)), "the text ends inside a code fence that is never closed; close it first")
    return written


def block_end(lines: list[str], start: int) -> int:
    """The line after the block that opens at `start`. One that lost its closing line ends with the last line that
    `block_text` writes."""
    after = range(start + 1, len(lines))
    marked = next((at for at in after if lines[at].startswith((OPENS, CLOSES))), start)
    if lines[marked].startswith(CLOSES):
        return marked + 1
    end = start + 1
    for at in after:
        if lines[at].startswith(OURS):
            end = at + 1
        elif lines[at].strip():
            break
    return end


def block_text(proof: Proof) -> str:
    """The block: one line for a program inside a comment, and the same facts in words under it."""
    # An angle bracket in a value could end the comment early.
    line = json.dumps(asdict(proof)).replace("<", "\\u003c").replace(">", "\\u003e")
    words = [
        *([verify_words(proof.verify)] if proof.verify else []),
        *map(round_words, proof.rounds),
        *(f"{FOLLOWED}{one.commit[:7]}: {after_words(one)}." for one in proof.after),
    ]
    said = [" ".join(one.split()) for one in words]
    return "\n".join([f"{OPENS} {FORMAT} {line} -->", TITLE, "", *said, CLOSES, ""])


def verify_words(verify: Verify) -> str:
    return f"{VERIFIED}{verify.commit[:7]}: gates {verify.gates}, criteria {verify.ac}, proof level {verify.rung}."


def round_words(one: Round) -> str:
    counts = [(outcome, sum(finding.outcome == outcome for finding in one.findings)) for outcome in OUTCOMES]
    found = ", ".join(f"{count} {outcome}" for outcome, count in counts if count) or "none"
    axes = "".join(f" {axis} {one.axes[axis]}." for axis in AXES if one.axes[axis] != COMPLETED)
    # A round recorded before there was a place for its comment: compost:finish posts it with this block.
    where = "No link to its comment was recorded" if one.comment == "in session" else f"[Its comment]({one.comment})"
    read = f"{REVIEWED}{one.round} ({one.path}) read up to {one.head[:7]}"
    return f"{read}. Findings: {found}.{axes} {where}."


def after_words(after: After) -> str:
    return {
        Kind.MERGE: "a merge of the target branch",
        Kind.VERSION: "only the version and the changelog",
        Kind.FIX: f"a fix for finding {after.finding}",
    }[after.kind]


def judge(facts: Facts) -> Verdict:
    """Whether verify and review covered the pull request's latest commit, and if not, what is missing."""
    try:
        proof = parse(facts.body)
    except NewerBlock:
        gaps = ["the proof block is newer than this check, which needs an update"]
    except ProofError:
        gaps = ["the proof block can't be read"]
    else:
        if proof is None or not (proof.verify or proof.rounds):
            gaps = ["no proof from verify or review"]
        else:
            gaps = [*verify_gaps(proof.verify, facts), *review_gaps(proof, facts)]
            if not gaps:
                return Verdict(State.PROVEN, proven_words(proof, facts))
    return Verdict(State.WAITING if facts.draft else State.MISSING, "; ".join(gaps))


def proven_words(proof: Proof, facts: Facts) -> str:
    fixes = sum(one.kind == Kind.FIX for one in proof.after)
    with_spec = [one for one in proof.complete if one.axes["Spec"] == COMPLETED]
    notes = [
        *(
            ["no spec to compare with"]
            if read_by(proof.complete, facts.commits) - read_by(with_spec, facts.commits)
            else []
        ),
        *([f"{fixes} fixed after review"] if fixes else []),
    ]
    return "; ".join([f"proven: verify and review cover {facts.head[:7]}", *notes])


def verify_gaps(verify: Verify | None, facts: Facts) -> list[str]:
    if not verify:
        return ["no verify on record"]
    return [] if verify.commit == facts.head else ["verify ran on an older commit"]


def review_gaps(proof: Proof, facts: Facts) -> list[str]:
    if not proof.rounds:
        return ["no review on record"]
    missed = unreviewed(proof, facts.commits)
    failed = incomplete(proof, missed, facts.commits)
    gaps = [f"review is incomplete on {' and '.join(failed)}"] if failed else []
    if still_open := sum(len(one.blocking) for one in proof.rounds):
        gaps.append(f"review has {still_open} open finding{'s' if still_open > 1 else ''}")
    if not facts.whole:
        gaps.append("too many commits to check")
    elif missed and not failed:
        more = f" and {len(missed) - 1} more" if len(missed) > 1 else ""
        gaps.append(f"not reviewed: {missed[0].sha[:7]}{more}")
    return gaps


def incomplete(proof: Proof, missed: list[Commit], commits: list[Commit]) -> list[str]:
    """The axes that failed in the last round, or in one that read commits no complete round did."""
    lacking = {commit.sha for commit in missed}
    failed = {
        axis
        for one in proof.rounds
        if one is proof.rounds[-1] or lacking & read_by([one], commits)
        for axis in one.failed
    }
    return [axis for axis in AXES if axis in failed]


def unreviewed(proof: Proof, commits: list[Commit]) -> list[Commit]:
    """The pull request's commits that no complete round read and the proof doesn't account for. A round that began
    partway leaves the commits before its base unread, and one that ended on a commit the branch no longer has read
    none of it."""
    covered = read_by(proof.complete, commits)
    listed = {one.commit: one.kind for one in proof.after}
    return [
        commit
        for commit in commits
        if commit.sha not in covered
        and (commit.sha not in listed or (listed[commit.sha] == Kind.MERGE and len(commit.parents) < 2))
    ]


def read_by(rounds: Iterable[Round], commits: list[Commit]) -> set[str]:
    graph = {commit.sha: commit for commit in commits}
    return set().union(*(behind(one.head, graph) - behind(one.base, graph) for one in rounds))


def behind(start: str, graph: dict[str, Commit]) -> set[str]:
    """`start` and every commit in `graph` that it was built on."""
    seen, waiting = set(), [start]
    while waiting:
        if (at := waiting.pop()) in graph and at not in seen:
            seen.add(at)
            waiting.extend(graph[at].parents)
    return seen


def outside(pull: dict, repository: str) -> str | None:
    """Why GitHub's `pull` gets no status in `repository`, or None when it does. A fork's token can't set one."""
    # GitHub leaves out the head's repository when a fork was deleted, and the author when an account was.
    if (pull["head"]["repo"] or {}).get("full_name") != repository:
        return "it comes from a fork"
    return "a bot opened it" if (pull["user"] or {}).get("type") == "Bot" else None
