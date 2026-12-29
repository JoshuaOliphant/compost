# ABOUTME: What makes a pull request proven, in one place: the proof block verify and review leave in its text, and the
# ABOUTME: rule that compares the block with the pull request's commits. The job, finish and the count all call it.
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, replace
from enum import Enum

from gate_record import prose_lines

CONTEXT = "compost/ready"
FORMAT = 1
OPENS, CLOSES = "<!-- compost-proof", "<!-- /compost-proof -->"
BLOCK = re.compile(r"<!-- compost-proof (\d+) (\{.*\}) -->\s*")
SHA = re.compile(r"[0-9a-f]{40}")
FINDING_ID = re.compile(r"[\w.-]{1,20}")
AXES = ("Standards", "Spec")
COMPLETED, SKIPPED, FAILED = "completed", "skipped", "failed"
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
class After:
    """A commit that came after the reviewed one, and why the review still counts."""

    commit: str
    kind: Kind
    finding: str = ""


@dataclass(frozen=True)
class Read:
    """What one round read: the commits `head` has and `base` lacks. `comment` links what it said."""

    base: str
    head: str
    comment: str = ""


@dataclass(frozen=True)
class Review:
    """One round, which read what `head` has and `base` lacks, or several joined: then `earlier` holds what the rounds
    before the last one read, and `findings` is every round's."""

    base: str
    head: str
    round: int
    path: str
    axes: dict[str, str]
    built_in: str
    findings: tuple[Finding, ...] = ()
    comment: str = ""
    earlier: tuple[Read, ...] = ()
    after: tuple[After, ...] = ()

    @property
    def failed(self) -> list[str]:
        return [axis for axis in AXES if self.axes[axis].startswith(FAILED)]

    @property
    def reads(self) -> tuple[Read, ...]:
        """What each complete round read, this one last."""
        return self.earlier if self.failed else (*self.earlier, Read(self.base, self.head, self.comment))


@dataclass(frozen=True)
class Proof:
    verify: Verify | None = None
    review: Review | None = None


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
    need(isinstance(value, str) and bool(SHA.fullmatch(value)), f"{name} must be a full commit SHA")
    return str(value)


def text(data: dict, name: str) -> str:
    value = data.get(name)
    need(isinstance(value, str) and bool(value.strip()), f"{name} must be text")
    return str(value)


def link(data: dict) -> str:
    value = data.get("comment", "")
    need(isinstance(value, str), "comment must be a link")
    return str(value)


def items(data: dict, name: str) -> list[dict]:
    value = data.get(name, [])
    need(isinstance(value, list) and all(isinstance(item, dict) for item in value), f"{name} must be a list of objects")
    return value


def read_range(data: dict) -> Read:
    return Read(sha(data, "base"), sha(data, "head"), link(data))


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
    return Finding(str(name), str(severity), str(outcome), tuple(sha({"commit": one}, "commit") for one in commits))


def read_after(data: dict, findings: set[str]) -> After:
    kind = data.get("kind")
    need(
        kind in [known.value for known in Kind],
        f"a later commit's kind must be one of {', '.join(k.value for k in Kind)}",
    )
    found = data.get("finding", "")
    need(kind != Kind.FIX or found in findings, "a fix must name a finding in the record")
    return After(sha(data, "commit"), Kind(kind), found if kind == Kind.FIX else "")


def read_review(record: object) -> Review:
    data = mapping(record, "review")
    axes = mapping(data.get("axes"), "axes")
    need(set(axes) == set(AXES), f"axes must name {' and '.join(AXES)}")
    for axis, status in axes.items():
        ran = isinstance(status, str) and (status == COMPLETED or re.fullmatch(rf"({SKIPPED}|{FAILED}): .+", status))
        need(bool(ran), f"{axis} must be {COMPLETED}, or {SKIPPED} or {FAILED} with a reason after a colon")
    count = data.get("round")
    if type(count) is not int or count < 1:
        raise ProofError("round must be a number from 1 up")
    need(data.get("path") in PATHS, f"path must be one of {', '.join(PATHS)}")
    findings = tuple(read_finding(item) for item in items(data, "findings"))
    ids = {finding.id for finding in findings}
    need(len(ids) == len(findings), "two findings share an id")
    return Review(
        base=sha(data, "base"),
        head=sha(data, "head"),
        round=count,
        path=str(data["path"]),
        axes=axes,
        built_in=text(data, "built_in"),
        findings=findings,
        comment=link(data),
        earlier=tuple(read_range(item) for item in items(data, "earlier")),
        after=tuple(read_after(item, ids) for item in items(data, "after")),
    )


def joined(before: Review | None, now: Review) -> Review:
    """`now` with what the rounds before it read and found. A finding `now` names again has the outcome `now` gives."""
    if before is None:
        return now
    named = {finding.id for finding in now.findings}
    kept = tuple(finding for finding in before.findings if finding.id not in named)
    others = {(one.base, one.head): one for one in before.reads + now.earlier}
    others.pop((now.base, now.head), None)
    return replace(now, earlier=tuple(others.values()), findings=kept + now.findings)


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
    except ValueError:
        data = None
    if data is None:
        raise ProofError("the proof block's first line is damaged")
    verify, review = data.get("verify"), data.get("review")
    return Proof(verify and read_verify(verify), review and read_review(review))


def put(body: str, proof: Proof) -> str:
    """`body` with `proof` where its proof block was, or at the end when it had none. Nothing else changes."""
    lines = [line for line, _ in prose_lines(body)]
    found = openings(body)
    for start in reversed(found):
        ends = (at for at in range(start + 1, len(lines)) if lines[at].startswith((CLOSES, OPENS)))
        end = next(ends, start)
        del lines[start : end + 1 if lines[end].startswith(CLOSES) else start + 1]
    if found:
        lines.insert(found[0], block_text(proof))
    else:
        rest = "".join(lines)
        lines += ["" if not rest or rest.endswith("\n") else "\n", "\n" if rest else "", block_text(proof)]
    written = "".join(lines)
    need(bool(openings(written)), "the text ends inside a code fence that is never closed; close it first")
    return written


def block_text(proof: Proof) -> str:
    """The block: one line for a program inside a comment, and the same facts in words under it."""
    held = {name: asdict(part) for name, part in (("verify", proof.verify), ("review", proof.review)) if part}
    # An angle bracket in a value could end the comment early.
    line = json.dumps(held).replace("<", "\\u003c").replace(">", "\\u003e")
    said = [
        *([verify_words(proof.verify)] if proof.verify else []),
        *([review_words(proof.review)] if proof.review else []),
    ]
    return "\n".join([f"{OPENS} {FORMAT} {line} -->", "**Proof**", "", *said, CLOSES, ""])


def verify_words(verify: Verify) -> str:
    return f"- Verify passed on {verify.commit[:7]}: gates {verify.gates}, criteria {verify.ac}, proof level {verify.rung}."


def comment_link(one: Review | Read) -> str:
    return f" [Its comment]({one.comment})." if one.comment else ""


def review_words(review: Review) -> str:
    counts = [(outcome, sum(finding.outcome == outcome for finding in review.findings)) for outcome in OUTCOMES]
    found = ", ".join(f"{count} {outcome}" for outcome, count in counts if count) or "none"
    axes = "".join(f" {axis} {review.axes[axis]}." for axis in AXES if review.axes[axis] != COMPLETED)
    before = "".join(
        f"\n  - Before it, a round read up to {one.head[:7]}.{comment_link(one)}" for one in review.earlier
    )
    later = "".join(f"\n  - After it, {one.commit[:7]}: {after_words(one)}." for one in review.after)
    return f"- Review round {review.round} ({review.path}) covered {review.head[:7]}. Findings: {found}.{axes}{comment_link(review)}{before}{later}"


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
        if proof is None or not (proof.verify or proof.review):
            gaps = ["no proof from verify or review"]
        else:
            gaps = [*verify_gaps(proof.verify, facts), *review_gaps(proof.review, facts)]
            if not gaps and proof.review:
                return Verdict(State.PROVEN, proven_words(proof.review, facts))
    return Verdict(State.WAITING if facts.draft else State.MISSING, "; ".join(gaps))


def proven_words(review: Review, facts: Facts) -> str:
    fixes = sum(one.kind == Kind.FIX for one in review.after)
    notes = [
        *(["no spec to compare with"] if review.axes["Spec"].startswith(SKIPPED) else []),
        *([f"{fixes} fixed after review"] if fixes else []),
    ]
    return "; ".join([f"proven: verify and review cover {facts.head[:7]}", *notes])


def verify_gaps(verify: Verify | None, facts: Facts) -> list[str]:
    if not verify:
        return ["no verify on record"]
    return [] if verify.commit == facts.head else ["verify ran on an older commit"]


def review_gaps(review: Review | None, facts: Facts) -> list[str]:
    if not review:
        return ["no review on record"]
    gaps = [f"review is incomplete on {' and '.join(review.failed)}"] if review.failed else []
    if still_open := sum(finding.blocks for finding in review.findings):
        gaps.append(f"review has {still_open} open finding{'s' if still_open > 1 else ''}")
    if not facts.whole:
        gaps.append("too many commits to check")
    elif not review.failed and (missed := unreviewed(review, facts.commits)):
        more = f" and {len(missed) - 1} more" if len(missed) > 1 else ""
        gaps.append(f"not reviewed: {missed[0].sha[:7]}{more}")
    return gaps


def unreviewed(review: Review, commits: list[Commit]) -> list[Commit]:
    """The pull request's commits that no round read and the review doesn't account for. A round that began partway leaves
    the commits before its base unread, and one that ended on a commit the branch no longer has read none of it."""
    graph = {commit.sha: commit for commit in commits}
    covered = set().union(*(behind(one.head, graph) - behind(one.base, graph) for one in review.reads))
    listed = {one.commit: one.kind for one in review.after}
    return [
        commit
        for commit in commits
        if commit.sha not in covered
        and (commit.sha not in listed or (listed[commit.sha] == Kind.MERGE and len(commit.parents) < 2))
    ]


def behind(start: str, graph: dict[str, Commit]) -> set[str]:
    """`start` and every commit in `graph` that it was built on."""
    seen, waiting = set(), [start]
    while waiting:
        if (at := waiting.pop()) in graph and at not in seen:
            seen.add(at)
            waiting.extend(graph[at].parents)
    return seen
