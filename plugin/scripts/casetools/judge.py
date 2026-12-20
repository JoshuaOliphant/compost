# ABOUTME: Judges a case's changes by its judging rules: whether an attempt solves it, whether the case is healthy,
# ABOUTME: whether the grader's controls hold, and which held-back test file a failing attempt fails on.
from __future__ import annotations

import shlex
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from casetools.process import COMMAND_TIMEOUT, run_command
from casetools.rules import Gate, Rules, test_modules
from casetools.sandbox import altered_tests, apply_patch, clone_at, fix_patch, stage_tests
from casetools.store import Case, git

OWN_WORK = "own work: "


@dataclass(frozen=True)
class Change:
    """A change from the case's start: `full` is all of it, `code` the same without test files."""

    full: bytes
    code: bytes


NOTHING = Change(b"", b"")


@dataclass(frozen=True)
class NoGates:
    @property
    def reason(self) -> str:
        return "no gates: docs/agents/testing.md has no Gates table with commands"


@dataclass(frozen=True)
class Setup:
    command: str

    @property
    def reason(self) -> str:
        return f"setup: {self.command}"


@dataclass(frozen=True)
class Altered:
    paths: tuple[str, ...]

    @property
    def reason(self) -> str:
        return f"held-back tests altered: {', '.join(self.paths)}"


@dataclass(frozen=True)
class GateFailed:
    name: str
    command: str

    @property
    def reason(self) -> str:
        return f"{self.name}: {self.command}"


@dataclass(frozen=True)
class OwnWork:
    """The change failed its own gates, with the tests it wrote, before the held-back tests were run."""

    inner: FailureKind

    @property
    def reason(self) -> str:
        return f"{OWN_WORK}{self.inner.reason}"


FailureKind = NoGates | Setup | Altered | GateFailed | OwnWork


@dataclass(frozen=True)
class Solved:
    tail: str
    reason = "solved"


@dataclass(frozen=True)
class Failed:
    kind: FailureKind
    tail: str

    @property
    def reason(self) -> str:
        return self.kind.reason


Verdict = Solved | Failed


@dataclass(frozen=True)
class Healthy:
    start_fails: str


@dataclass(frozen=True)
class Unhealthy:
    side: Literal["case", "fix", "start"]
    check: str
    tail: str


@dataclass(frozen=True)
class ControlsHeld:
    names: tuple[str, ...]


@dataclass(frozen=True)
class ControlBroke:
    name: str
    expected: Literal["solved", "unsolved"]
    check: str | None
    tail: str


@dataclass(frozen=True)
class Attribution:
    """Each held-back test file the change fails on its own, or why no file can be blamed."""

    flagged: list[dict]
    unattributed: str | None = None
    tail: str | None = None


def delete_first_test(case: Case) -> Callable[[Path], None]:
    def tamper(clone: Path) -> None:
        (clone / case.tests[0]).unlink(missing_ok=True)

    return tamper


class Judge:
    """One case judged by its rules, read once at its fix commit."""

    def __init__(self, repo: Path, case: Case, timeout: float = COMMAND_TIMEOUT) -> None:
        self.repo = repo
        self.case = case
        self.timeout = timeout
        self.rules = Rules.read(repo, case.fix)

    def verdict(self, change: Change) -> Verdict:
        """Whether `change`, applied at the start, solves the case. Without a held-back test command, its code with the
        held-back tests in place must pass every gate. With one (a repo whose coverage gate needs the change's own
        tests), the whole change must pass every gate as it stands, then its code must pass the held-back tests run by
        that command, so tests the change wrote count toward its gates but never toward the held-back check."""
        return self._verdict(change)

    def attempt(self, clone: Path) -> Change:
        """What the agent changed in `clone` since the start, committed or not, as binary patches; the code patch
        leaves out every test file it added, changed or deleted, so the held-back check rests on the held-back tests
        and the start's own, never on tests the attempt wrote or edited."""
        git(clone, "add", "-A")
        names = git(clone, "diff", "--cached", "--name-only", "-z", "--no-renames", self.case.start).split("\0")
        excluded = [path for path in names if path and self.rules.is_test(path)]
        return Change(full=self._staged_diff(clone, []), code=self._staged_diff(clone, excluded))

    def reference(self) -> Change:
        return Change(full=fix_patch(self.repo, self.case, tests=True), code=fix_patch(self.repo, self.case))

    def health(self) -> Healthy | Unhealthy:
        """Healthy when the fix commit passes the held-back tests and every gate, and the start commit fails with the
        held-back tests added but passes every gate without them, so the held-back tests are what fails it."""
        if not self.case.tests:
            return Unhealthy("case", "no held-back tests left", "")
        fixed = self._run(self.case.fix)
        if isinstance(fixed, Failed):
            return Unhealthy("fix", fixed.reason, fixed.tail)
        started = self._run(self.case.start, command=self.rules.held_back)
        if isinstance(started, Solved):
            return Unhealthy("start", "the held-back tests pass without the fix", started.tail)
        bare = self._run(self.case.start, staged=False)
        if isinstance(bare, Failed):
            return Unhealthy("start", f"the start fails without the held-back tests: {bare.reason}", bare.tail)
        return Healthy(started.reason)

    def controls(self) -> ControlsHeld | ControlBroke:
        """The grader's controls, each from the start commit: the fix applied as a patch scores solved, nothing applied
        scores unsolved, and the fix with a held-back test deleted after setup scores unsolved."""
        fix = self.reference()
        controls: tuple[tuple[str, bool, Callable[[], Verdict]], ...] = (
            ("fix", True, lambda: self._verdict(fix)),
            ("nothing", False, lambda: self._verdict(NOTHING)),
            ("fix with a held-back test deleted", False, lambda: self._verdict(fix, delete_first_test(self.case))),
        )
        for name, expected, run in controls:
            result = run()
            if isinstance(result, Solved) != expected:
                check = result.reason if isinstance(result, Failed) else None
                return ControlBroke(name, "solved" if expected else "unsolved", check, result.tail)
        return ControlsHeld(tuple(name for name, _, _ in controls))

    def attribute(self, change: Change) -> Attribution:
        """Each held-back test file that `change` fails when it is the only one in place. Without a held-back test
        command the change must first pass every gate with only the support files in place, or no file is to blame;
        with one, the change already passed its own gates and only the held-back files are judged."""
        modules = test_modules(self.case)
        support = [path for path in self.case.tests if path not in modules]
        if self.rules.held_back is None:
            bare = self._run(self.case.start, change.code, only=support)
            if isinstance(bare, Failed):
                return Attribution([], f"the attempt fails with no held-back test in place: {bare.reason}", bare.tail)
        flagged = []
        for test in modules:
            alone = self._run(self.case.start, change.code, only=[*support, test], command=self.rules.held_back)
            if isinstance(alone, Failed):
                flagged.append({"test": test, "check": alone.reason, "output": alone.tail})
        return Attribution(flagged)

    def _verdict(self, change: Change, tamper: Callable[[Path], None] | None = None) -> Verdict:
        if self.rules.held_back is None:
            return self._run(self.case.start, change.code, tamper=tamper)
        own = self._run(self.case.start, change.full, staged=False)
        if isinstance(own, Failed):
            return Failed(OwnWork(own.kind), own.tail)
        return self._run(self.case.start, change.code, command=self.rules.held_back, tamper=tamper)

    def _run(
        self,
        at: str,
        patch: bytes = b"",
        *,
        staged: bool = True,
        only: list[str] | None = None,
        command: str | None = None,
        tamper: Callable[[Path], None] | None = None,
    ) -> Verdict:
        """Score a fresh clone at `at` with `patch` applied. Solved only when, with the held-back tests restored, the
        setup step and every gate pass. `only` restores just those held-back files and removes the rest; `staged=False`
        scores the clone's own test files with no held-back one added; `tamper` runs after setup; `command` replaces the
        gates with the held-back test command over the held-back test files in place."""
        with clone_at(self.repo, at) as clone:
            apply_patch(clone, patch)
            if not self.rules.gates:
                return Failed(NoGates(), "")
            if staged:
                stage_tests(clone, self.repo, self.case, only)
            for step in self.rules.setup:
                passed, tail = run_command(step, clone, self.timeout)
                if not passed:
                    return Failed(Setup(step), tail)
            if tamper:
                tamper(clone)
            altered = altered_tests(clone, self.repo, self.case) if staged and only is None else []
            if altered:
                return Failed(Altered(tuple(altered)), "")
            gates = list(self.rules.gates)
            if command:
                paths = [path for path in test_modules(self.case) if only is None or path in only]
                gates = [Gate("held-back tests", command.replace("{tests}", " ".join(map(shlex.quote, paths))))]
            tail = ""
            for gate in gates:
                passed, tail = run_command(gate.command, clone, self.timeout)
                if not passed:
                    return Failed(GateFailed(gate.name, gate.command), tail)
            return Solved(tail)

    def _staged_diff(self, clone: Path, excluded: list[str]) -> bytes:
        tests_out = [f":(top,literal,exclude){path}" for path in excluded]
        return subprocess.run(
            ["git", "-C", str(clone), "diff", "--cached", "--binary", "--no-renames", "--no-ext-diff", "--no-textconv"]
            + [self.case.start, "--", ":/", *tests_out],
            check=True,
            capture_output=True,
        ).stdout
