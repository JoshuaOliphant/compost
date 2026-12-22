# ABOUTME: Finds redundant tests for compost:thin: per-test coverage narrows the candidates, a full kill matrix
# ABOUTME: (every failing test per mutant, not the first) proves which ones no mutant needs. `survivors` runs the
# ABOUTME: mutants on a branch's changed lines for compost:verify. Mutant runs need pytest and cosmic-ray.
import argparse
import ast
import contextlib
import ctypes
import hashlib
import importlib.abc
import importlib.machinery
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, cast
from decimal import Decimal
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def covered_lines(contexts: dict) -> dict[str, set[tuple[str, int]]]:
    """Map each test node id to the (file, line) pairs it ran, from `coverage json --show-contexts`."""
    lines = defaultdict(set)
    for path, info in contexts["files"].items():
        for line, names in info["contexts"].items():
            for name in names:
                # the empty context is import time, which belongs to no test; the phase is one field after the
                # last |, and a parameter id may hold a | of its own
                if name:
                    lines[name.rsplit("|", 1)[0]].add((path, int(line)))
    return dict(lines)


def greedy_cover(sets: dict[str, set], covered: frozenset | set = frozenset()) -> list[str]:
    """The tests a greedy set cover keeps beyond `covered`: each pick adds the most not yet covered, ties by name."""
    universe = set().union(covered, *sets.values())
    covered, keep, pool = set(covered), [], dict(sets)
    while covered != universe:
        best = max(sorted(pool), key=lambda name: len(pool[name] - covered))
        keep.append(best)
        covered |= pool.pop(best)
    return keep


def candidates(contexts: dict) -> dict:
    """Tests whose lines are the same as, or inside, another test's. Leads only: a line run is not a line checked."""
    lines = covered_lines(contexts)
    groups = defaultdict(list)
    for name in sorted(lines):
        groups[frozenset(lines[name])].append(name)
    same = [names for names in groups.values() if len(names) > 1]
    inside = {}
    for small, names in groups.items():
        bigger = [big for big in groups if len(small) < len(big) and small <= big]
        if bigger:
            for name in names:
                inside[name] = groups[min(bigger, key=len)][0]
    return {
        "tests": len(lines),
        "same_lines": same,
        "inside": inside,
        "cover_keeps": len(greedy_cover(lines)),
        "candidates": sorted({name for names in same for name in names} | set(inside)),
    }


class BaselineError(Exception):
    pass


class TimedOut:
    """What fork_runs returns for a run it killed at its deadline, so a hang is never read as a crash or a kill."""


TIMED_OUT = TimedOut()


OWN = "thin/"  # the operators below, for breaks cosmic-ray never makes; `--operators stock` leaves them out
PREDICATE_CALLS = {"isinstance", "issubclass", "hasattr", "callable", "all", "any", "bool"}
PREDICATE_METHODS = {"startswith", "endswith", "exists", "isdigit", "isalpha", "isalnum", "isspace", "isupper",
                     "islower", "isidentifier", "isdisjoint", "issubset", "issuperset"}  # and any is_* or has_*  # fmt: skip
RETURN_CONSTANTS = {"bool": ["True", "False"], "str": ['""'], "list": ["[]"], "dict": ["{}"], "set": ["set()"],
                    "tuple": ["()"], "int": ["0"], "float": ["0.0"]}  # fmt: skip
SAME_TYPE_METHODS = {"strip", "lstrip", "rstrip", "removeprefix", "removesuffix", "lower", "upper", "casefold",
                     "replace", "expanduser", "resolve", "absolute"}  # fmt: skip
ORDERINGS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
WRAPPERS = {"sorted", "fromkeys"}  # `sorted(xs)` and `dict.fromkeys(xs)` become `xs`


def predicate_shaped(value: ast.expr) -> bool:
    """Whether a returned expression reads as a yes or no, so its function gets True and False as constants."""
    if isinstance(value, (ast.Compare, ast.BoolOp)) or isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not):
        return True
    if isinstance(value, ast.Constant):
        return isinstance(value.value, bool)
    if isinstance(value, ast.Call):
        func = value.func
        if isinstance(func, ast.Name):
            return func.id in PREDICATE_CALLS
        return isinstance(func, ast.Attribute) and (
            func.attr in PREDICATE_METHODS or func.attr.startswith(("is_", "has_"))
        )
    return False


def kinds(annotation: ast.expr) -> list[str]:
    """The type names an annotation allows, lowercased: `Optional["List[str]"]` gives list and none."""
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):  # a forward reference
        return kinds(ast.parse(annotation.value, mode="eval").body)
    if isinstance(annotation, ast.BinOp):  # X | Y
        return kinds(annotation.left) + kinds(annotation.right)
    if isinstance(annotation, ast.Subscript):
        outer = kinds(annotation.value)
        inner = annotation.slice.elts if isinstance(annotation.slice, ast.Tuple) else [annotation.slice]
        if outer == ["optional"]:
            return [*kinds(inner[0]), "none"]
        return [kind for part in inner for kind in kinds(part)] if outer == ["union"] else outer
    name = annotation.attr if isinstance(annotation, ast.Attribute) else getattr(annotation, "id", "none")
    return [name.lower()]


def return_constants(function: ast.FunctionDef | ast.AsyncFunctionDef, value: ast.expr) -> list[str]:
    """The constants a `return value` in `function` is swapped for: by its annotation, else by the value's shape."""
    if function.returns is not None:
        found = [constant for kind in kinds(function.returns) for constant in RETURN_CONSTANTS.get(kind, ["None"])]
    else:
        found = ["True", "False"] if predicate_shaped(value) else ["None"]
    return [constant for constant in dict.fromkeys(found) if constant != ast.unparse(value)]


def nudged(literal: str) -> list[str]:
    """A float threshold one step either side, the step one digit finer than the literal: 0.7 gives 0.69 and 0.71."""
    value = Decimal(literal.replace("_", ""))
    step = Decimal(1).scaleb(cast(int, value.as_tuple().exponent) - 1)
    return [str(value - step), str(value + step)]


def breaks(tree: ast.Module, source: str, parents: dict[ast.AST, ast.AST]):
    """Yield (operator, node, text, expression) for each break of the module: put `text` where `node` is.

    An expression's text is parenthesized when it goes in; a statement's goes in as it is.
    """
    annotations = {
        id(part)
        for node in ast.walk(tree)
        for field in ("annotation", "returns")
        if isinstance(getattr(node, field, None), ast.expr)
        for part in ast.walk(getattr(node, field))
    }  # fmt: skip

    def segment(node: ast.AST) -> str:
        return ast.get_source_segment(source, node) or ""

    for node in ast.walk(tree):
        parent = parents.get(node)
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            or (isinstance(node, ast.If) and not node.orelse and not segment(node).startswith("elif"))
        ):
            yield "thin/DeleteStatement", node, "pass", False
        elif isinstance(node, ast.Return) and node.value is not None:
            function = cast(ast.AST, parent)
            while not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
                function = parents[function]
            if not isinstance(function, ast.Module):
                for constant in return_constants(function, node.value):
                    yield "thin/ReturnConstant", node.value, constant, True
        elif isinstance(node, ast.BoolOp):
            joiner = " and " if isinstance(node.op, ast.And) else " or "
            for drop in range(len(node.values)):
                kept = [f"({segment(value)})" for index, value in enumerate(node.values) if index != drop]
                yield "thin/DropTerm", node, joiner.join(kept), True
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("all", "any"):
            [terms] = node.args if len(node.args) == 1 else [None]
            if isinstance(terms, (ast.List, ast.Tuple, ast.Set)) and len(terms.elts) > 1:
                for drop in range(len(terms.elts)):
                    kept = ", ".join(segment(elt) for index, elt in enumerate(terms.elts) if index != drop)
                    yield "thin/DropTerm", node, f"{node.func.id}([{kept}])", True
        elif isinstance(node, (ast.Constant, ast.JoinedStr)) and isinstance(getattr(node, "value", ""), str):
            # An f-string goes whole; its literal parts, docstrings, and annotations are left alone.
            if not isinstance(parent, (ast.Expr, ast.JoinedStr, ast.FormattedValue)) and id(node) not in annotations:
                other = (
                    "YY" if getattr(node, "value", None) == "XX" else "XX"
                )  # nothing of the original left for `in` or a regex to find
                yield "thin/ReplaceString", node, repr(other), True
        elif isinstance(node, ast.Constant) and type(node.value) is float:
            if isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.USub):  # -0.5 is a unary minus on 0.5
                node, parent = parent, parents[parent]
            ordered = isinstance(parent, ast.Compare) and all(isinstance(op, ORDERINGS) for op in parent.ops)
            scope = cast(ast.AST, parent)
            while not isinstance(scope, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                scope = parents[scope]
            if ordered or isinstance(scope, ast.Module):  # compared here, or a module or class constant read later
                for text in nudged(segment(node)):
                    yield "thin/NudgeThreshold", node, text, True
        if isinstance(node, ast.Call) and not isinstance(parent, ast.Expr):  # a call statement is deleted instead
            name = getattr(node.func, "attr", getattr(node.func, "id", None))
            if isinstance(node.func, ast.Attribute) and name in SAME_TYPE_METHODS:
                yield "thin/DropCall", node, segment(node.func.value), True
            elif name in WRAPPERS and len(node.args) == 1:
                yield "thin/DropCall", node, segment(node.args[0]), True


def own_mutants(module: str) -> list[dict]:
    """The breaks cosmic-ray has no operator for (#124), each the span of `module` it replaces and its new text."""
    source = Path(module).read_text()
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found, counts = [], defaultdict(int)
    for operator, node, text, expression in breaks(tree, source, parents):
        span = [node.lineno, node.col_offset, node.end_lineno, node.end_col_offset]
        statement = node
        while not isinstance(statement, ast.stmt):
            statement = parents[statement]
        # Coverage records a statement on its first line, so a break further down it goes by that line.
        found.append({"module": module, "operator": operator, "occurrence": counts[operator],
                      "line": statement.lineno, "args": {"span": span, "text": text, "expression": expression}})  # fmt: skip
        counts[operator] += 1
    return found


def splice(source: str, span: list[int], text: str, expression: bool) -> str | None:
    """`source` with `text` in place of the span, padded so no line moves; None when the result doesn't parse.

    ast's columns count UTF-8 bytes, so the splice works on bytes.
    """
    data = source.encode()
    starts = [0]
    for line in data.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    begin, end = starts[span[0] - 1] + span[1], starts[span[2] - 1] + span[3]
    pad = "\n" * max(0, data[begin:end].count(b"\n") - text.count("\n"))
    new = f"({text}{pad})" if expression else text + pad
    mutated = (data[:begin] + new.encode() + data[end:]).decode()
    try:
        ast.parse(mutated)
    except SyntaxError:
        return None
    return mutated


def mutants(module: str, own: bool = True) -> list[dict]:
    """Every mutation cosmic-ray would make in one module, and with `own` thin's own operators too, in line order."""
    from cosmic_ray.commands.init import _all_work_items  # noqa: PLC2701 - how cosmic-ray init lists mutants

    found = [
        {"module": module, "operator": m.operator_name, "args": m.operator_args, "occurrence": m.occurrence,
         "line": m.start_pos[0]}
        for item in _all_work_items([Path(module)], {})
        for m in item.mutations
    ]  # fmt: skip
    if own:
        found += own_mutants(module)
    return sorted(found, key=lambda m: (m["line"], m["operator"], m["occurrence"]))


def mutate(source: str, mutant: dict) -> str | None:
    """The mutated source, or None when the mutant can't be made (cosmic-ray's AST walk crashes on a few)."""
    if mutant["operator"].startswith(OWN):
        return splice(source, **mutant["args"])
    from cosmic_ray.mutating import mutate_code
    from cosmic_ray.plugins import get_operator

    try:
        return mutate_code(source, get_operator(mutant["operator"])(**mutant["args"]), mutant["occurrence"])
    except AttributeError:  # seen on a node parso builds without a `value`
        return None


class MutatedSource(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Serves one file's mutated source to whatever imports it, so the file on disk never changes."""

    def __init__(self, path: str, source: str):
        self.path, self.source = Path(path).resolve(), source

    def find_spec(self, name, path=None, target=None):
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is not None and spec.origin and Path(spec.origin).resolve() == self.path:
            spec.loader = self
            return spec
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(compile(self.source, str(self.path), "exec"), module.__dict__)  # noqa: S102 - running the mutant is the point


def junit_key(node_id: str) -> tuple[str, str]:
    """The (classname, name) pair pytest's junit report writes for a node id; parameters may themselves hold `::`."""
    address, bracket, params = node_id.partition("[")
    path, *scopes, name = address.split("::")
    return (".".join([path.removesuffix(".py").replace("/", "."), *scopes]), name + bracket + params)


class Report:
    """What one run's junit report says about the tests it was asked to run."""

    def __init__(self, path: Path, tests: list[str]):
        by_key = {junit_key(test): test for test in tests}
        self.named, self.failed, self.strays = set(), set(), []
        for case in ET.parse(path).getroot().iter("testcase"):
            test = by_key.get((case.get("classname"), case.get("name")))
            broke = case.find("failure") is not None or case.find("error") is not None
            if test is not None:
                self.named.add(test)
                if broke:
                    self.failed.add(test)
            elif broke:  # a collection error, or a junit_prefix that changes every classname
                self.strays.append(f"{case.get('classname')}::{case.get('name')}")


def read_report(report: Path, tests: list[str]) -> Report | None:
    """The run's report, or None when it left none (a crash or a timeout)."""
    return Report(report, tests) if report.exists() else None


def run_child(pytest_args: list[str], tests: list[str], report: Path, module: str | None, source: str | None):
    """Run pytest in this forked process, with the mutant served from memory, then exit without returning."""
    import pytest

    os.setsid()  # its own process group, so the parent can stop whatever the tests start along with it
    quiet = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):  # an open stdin lets a mutant that reads it block until the timeout
        os.dup2(quiet, fd)
    sys.dont_write_bytecode = True
    # Run as a script, this directory is sys.path[0], and its modules would shadow the project's of the same name.
    sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != SCRIPTS]
    if module is not None:
        sys.meta_path.insert(0, MutatedSource(module, cast(str, source)))
    # os._exit skips pytest's cleanup, so each child's tmp_path lives under a directory the parent removes.
    basetemp = report.with_suffix(".tmp")
    code = 1
    try:
        code = int(pytest.main([*pytest_args, f"--basetemp={basetemp}", f"--junitxml={report}", *tests]))
    finally:
        os._exit(code)


def stop_group(pid: int) -> None:
    """Kill what is left of a child's process group: a mutant can leave a test's own subprocesses running."""
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


PR_SET_CHILD_SUBREAPER = 36  # from <sys/prctl.h>


def adopt_orphans(on: bool) -> bool:
    """Have orphaned descendants reparent to this process, not init (Linux only); False where it can't.

    A child's process group isn't enough: a process that starts a session of its own leaves the group, and thin.py's
    own tests do that, since each forked run calls `setsid`. Under a mutant of thin.py, those nested runs outlive
    their run and pile up (#128). Adopted, they come back here once their parent is gone, to be killed.
    """
    try:
        return ctypes.CDLL(None, use_errno=True).prctl(PR_SET_CHILD_SUBREAPER, int(on), 0, 0, 0) == 0
    except AttributeError:  # no prctl, as on macOS
        return False


def parent_of(pid: int) -> int | None:  # pragma: linux-only
    """A process's parent id from /proc, or None once it is gone."""
    with contextlib.suppress(OSError):
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
    return None


def kill_orphans(running: dict) -> int:  # pragma: linux-only
    """Kill and reap every child of this process that no job started: what a finished or killed run left behind."""
    me = os.getpid()
    orphans = [int(e.name) for e in Path("/proc").iterdir() if e.name.isdigit() and int(e.name) not in running]
    orphans = [pid for pid in orphans if parent_of(pid) == me]
    for pid in orphans:
        stop_group(pid)  # one that left with setsid leads a group of its own
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(ChildProcessError):
            os.waitpid(pid, 0)
    return len(orphans)


def fork_runs(jobs: list[tuple], pytest_args: list[str], timeout: float, workers: int,
              finished=None) -> list[Report | TimedOut | None]:  # fmt: skip
    """Run each (module, source, tests) job in a child forked from this already-warm process, `workers` at a time.

    Forking skips the interpreter start and pytest import that dominate a short test run, and serving the mutant
    from memory leaves the tree untouched, so the children can run side by side. `finished(index, result)` is
    called as each job finishes, so a caller can keep what a run that later dies has already found.
    """
    import pytest  # noqa: F401 - imported before forking so that no child pays for it

    results = {}
    adopted = adopt_orphans(True)
    with tempfile.TemporaryDirectory() as tmp:
        pending, running = list(enumerate(jobs)), {}
        try:
            while pending or running:
                while pending and len(running) < workers:
                    index, (module, source, tests) = pending.pop(0)
                    report = Path(tmp) / f"{index}.xml"
                    pid = os.fork()
                    if pid == 0:
                        run_child(pytest_args, tests, report, module, source)
                    running[pid] = (index, tests, report, time.monotonic() + timeout)
                for pid, (index, tests, report, deadline) in list(running.items()):
                    done, _ = os.waitpid(pid, os.WNOHANG)
                    if not done and time.monotonic() < deadline:
                        continue
                    stop_group(pid)
                    if not done:
                        os.waitpid(pid, 0)
                    results[index] = read_report(report, tests) if done else TIMED_OUT
                    del running[pid]
                    if adopted:  # pragma: linux-only
                        kill_orphans(running)
                    if finished:
                        finished(index, results[index])
                time.sleep(0.005)
        finally:  # a `finished` that raised leaves runs going: stop them before their reports' folder goes
            for pid in running:
                stop_group(pid)
                os.waitpid(pid, 0)
            if adopted:  # pragma: linux-only
                while kill_orphans({}):  # an orphan's own children come back once it is killed
                    pass
                adopt_orphans(False)
    return [results[index] for index in range(len(jobs))]


def check_baseline(tests: list[str], pytest_args: list[str], timeout: float | None) -> float:
    """Raise unless the unmutated tests all pass and the report names each one; return the timeout to run mutants by.

    Under a broken setup every run fails, and every mutant would read as killed. With no timeout given, a mutant
    gets ten times what the baseline took, and never less than 30 seconds.
    """
    started = time.monotonic()
    [baseline] = fork_runs([(None, None, tests)], pytest_args, timeout or 3600, 1)
    if not isinstance(baseline, Report):
        raise BaselineError("the unmutated tests left no report: check the interpreter has pytest and the tests import")
    if baseline.strays:
        raise BaselineError(f"the report names a failure no selected test matches: {baseline.strays[0]}")
    if baseline.failed:
        raise BaselineError(f"{len(baseline.failed)} tests fail unmutated, e.g. {min(baseline.failed)}: fix them first")
    if missing := set(tests) - baseline.named:
        raise BaselineError(
            f"the report never names {min(missing)}: check junit_prefix, and that thin runs from the rootdir"
        )
    return timeout or max(30.0, 10 * (time.monotonic() - started))


class Coverage:
    """Which tests run each line, from `coverage json --show-contexts`, with every path relative to the working directory.

    Relative, because git names changed files that way and a journal must match from one run to the next.
    """

    def __init__(self, contexts: dict):
        on_line = defaultdict(set)
        for name, pairs in covered_lines(contexts).items():
            for path, line in pairs:
                on_line[(os.path.relpath(path), line)].add(name)
        self.on_line: dict[tuple[str, int], set[str]] = dict(on_line)
        self.import_time = {(os.path.relpath(path), int(line)) for path, info in contexts["files"].items()
                            for line, names in info["contexts"].items() if "" in names}  # fmt: skip
        self.tests = {test for tests in on_line.values() for test in tests}


@dataclass(frozen=True)
class Mutant:
    """One mutant thin can make, the tests to run it against, and the mutated module those runs import."""

    module: str
    line: int
    operator: str
    occurrence: int
    mutated: str  # the first line the mutant changes
    covering: tuple[str, ...]
    source: str = field(repr=False)

    def row(self) -> dict:
        return {"module": self.module, "operator": self.operator, "occurrence": self.occurrence, "line": self.line,
                "mutated": self.mutated, "covering": list(self.covering)}  # fmt: skip


def plan_mutants(targets: dict[tuple[str, int], Iterable[str]], own: bool,
                 admit: Callable[[dict], bool] = lambda mutant: True) -> list[Mutant]:  # fmt: skip
    """Each mutant on a target (module, line) that `admit` lets in and can be made, run against that line's tests."""
    planned = []
    for module in sorted({path for path, _ in targets}):
        source = Path(module).read_text()
        for mutant in mutants(module, own):
            tests = targets.get((module, mutant["line"]))
            if tests is None or not admit(mutant) or (mutated := mutate(source, mutant)) is None:
                continue
            planned.append(Mutant(module, mutant["line"], mutant["operator"], mutant["occurrence"],
                                  first_difference(source, mutated), tuple(sorted(tests)), mutated))  # fmt: skip
    return planned


def plan_matrix(contexts: dict, only: list[str] | None, own: bool) -> tuple[list[str], list[Mutant]]:
    """The selected tests, and each mutant on a line they cover, run against every test covering that line.

    A threshold set at import, `FOUND = 0.7`, runs under no test: it is tried on its module's selected tests.
    """
    coverage = Coverage(contexts)
    selected = coverage.tests & set(only) if only is not None else coverage.tests
    wanted = {place: tests for place, tests in coverage.on_line.items() if tests & selected}
    in_module = defaultdict(set)
    for (module, _), tests in wanted.items():
        in_module[module] |= tests
    at_import = {(module, line): in_module[module] for module, line in coverage.import_time
                 if module in in_module and (module, line) not in coverage.on_line}  # fmt: skip

    def admit(mutant: dict) -> bool:
        return (mutant["module"], mutant["line"]) in wanted or mutant["operator"] == "thin/NudgeThreshold"

    return sorted(selected), plan_mutants(wanted | at_import, own, admit)


def plan_survivors(contexts: dict, changed: dict[str, set[int]], own: bool) -> list[Mutant]:
    """Each mutant on a changed line, run against the tests covering it.

    A changed line no test runs, such as a module constant or a default argument that runs only at import, is tried
    against the whole suite, since coverage credits import-time lines to no test.
    """
    coverage = Coverage(contexts)
    targets = {(module, line): coverage.on_line.get((module, line), coverage.tests)
               for module, lines in changed.items() for line in lines}  # fmt: skip
    return plan_mutants(targets, own)


@dataclass(frozen=True)
class Outcome:
    """What one mutant's run came to. A crash or a timeout is no test's verdict, so it names no failing test."""

    kind: Literal["killed", "survived", "timed_out", "crashed"]
    failed: tuple[str, ...] = ()


def outcome_of(report: Report | TimedOut | None) -> Outcome:
    if isinstance(report, TimedOut):
        return Outcome("timed_out")
    if report is None or report.strays:  # no report, or a collection error: the run broke before any test judged
        return Outcome("crashed")
    return Outcome("killed", tuple(sorted(report.failed))) if report.failed else Outcome("survived")


def covering_tests(planned: list[Mutant]) -> list[str]:
    """Every test some planned mutant runs: what the baseline must see pass."""
    return sorted({test for mutant in planned for test in mutant.covering})


def run_mutants(planned: list[Mutant], pytest_args: list[str], timeout: float, workers: int, *, every_killer: bool,
                on_outcome: Callable[[int, Outcome], None] | None = None) -> list[Outcome]:  # fmt: skip
    """Run each mutant against its covering tests, all of them with `every_killer`, else up to the first failure.

    `on_outcome(index, outcome)` is called as each run ends, so a caller keeps what a run that later dies found.
    """
    jobs = [(mutant.module, mutant.source, list(mutant.covering)) for mutant in planned]
    args = pytest_args if every_killer else [*pytest_args, "-x"]

    def finished(index: int, report: Report | TimedOut | None) -> None:
        if on_outcome:
            on_outcome(index, outcome_of(report))

    return [outcome_of(report) for report in fork_runs(jobs, args, timeout, workers, finished)]


JOURNAL = "matrix.jsonl"  # where `matrix` journals its rows, beside the contexts file it reads


def stamp_path(journal: Path) -> Path:
    """Beside the journal: a hash of each test file its rows ran, so a resume can tell which tests changed since."""
    return journal.with_name(journal.name + ".tests")


def files_run(tests: list[str]) -> set[str]:
    """Each test file the node ids name, with every conftest.py from its directory up to the working directory."""
    named = {Path(test.split("::")[0]) for test in tests}
    return {str(path) for path in named} | {str(folder / "conftest.py") for path in named for folder in path.parents}


def test_files(tests: list[str]) -> dict[str, str]:
    files = sorted(files_run(tests))
    return {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() if Path(name).is_file() else "" for name in files}


def kill_matrix(selected: list[str], planned: list[Mutant], pytest_args: list[str], timeout: float | None,
                workers: int, log=print, journal: Path | None = None, resume: Sequence[dict] = ()) -> dict:  # fmt: skip
    """Run each planned mutant against every test covering its line; record each killer.

    Only the selected tests are mutated over every line they run, so only they can be judged from the result. The
    tests must pass unmutated first: under a broken setup every run fails, every test kills every mutant, and the
    verdict would call all but one of them redundant. With no `timeout`, a mutant's run gets ten times the
    baseline's wall time, at least 30 seconds: a mutant that hangs costs that, not a fixed five minutes.

    Each row is appended to `journal` as its run ends. Rows in `resume`, a killed run's journal, are kept for the
    mutants they still describe and those mutants aren't run again; the baseline runs regardless, since the code
    may have changed since. A row whose covering tests sit in a file that changed since the journal's stamp runs
    again too: its killers were found by the old tests.
    """
    if not planned:  # with no node ids, pytest would run the whole suite
        return {"selected": selected, "mutants": []}
    everyone = covering_tests(planned)
    timeout = check_baseline(everyone, pytest_args, timeout)
    made = [mutant.row() for mutant in planned]
    earlier = {mutant_id(row): row for row in resume}
    stamp = test_files(everyone)
    before = stamp_path(journal) if journal is not None else None
    old = json.loads(before.read_text()) if resume and before is not None and before.exists() else None
    changed = {name for name, digest in stamp.items() if old is not None and old.get(name) != digest}
    if changed:
        log(f"tests changed since the journal, so their mutants run again: {', '.join(sorted(changed))}")
    rows = [None if changed & files_run(row["covering"]) else journaled(row, earlier)
            for row in made]  # fmt: skip
    if resume:
        log(
            f"{len(rows) - rows.count(None)} of {len(resume)} journaled rows resumed; the rest name no mutant made now "
            "or ran tests that changed"
        )
    if journal is not None:  # rewritten only past the baseline, so a resume that fails it keeps its rows
        fresh = journal.with_name(journal.name + ".tmp")  # renamed over it, so a kill mid-write loses nothing
        fresh.write_text("".join(json.dumps(row) + "\n" for row in rows if row is not None))
        os.replace(fresh, journal)
        stamp_path(journal).write_text(json.dumps(stamp))
    todo = [index for index, row in enumerate(rows) if row is None]
    done = 0

    def finished(index: int, outcome: Outcome) -> None:
        nonlocal done
        row = made[todo[index]]
        broke = outcome.kind in ("crashed", "timed_out")  # a broken run kills every covering test
        row["killers"] = row["covering"] if broke else list(outcome.failed)
        if broke:
            row[outcome.kind] = True
        rows[todo[index]] = row
        if journal is not None:
            with journal.open("a") as out:
                out.write(json.dumps(row) + "\n")
        log(f"{mutant_id(row)} killed by {len(row['killers'])}/{len(row['covering'])}")
        done += 1
        if done % 100 == 0 or done == len(todo):
            log(f"{done}/{len(todo)} mutants run")

    run_mutants([planned[index] for index in todo], pytest_args, timeout, workers, every_killer=True,
                on_outcome=finished)  # fmt: skip
    return {"selected": selected, "mutants": rows}


def read_journal(path: Path) -> list[dict]:
    """The rows a matrix run journaled, one JSON object a line; a run killed mid-write leaves a last line torn."""
    rows = []
    for line in path.read_text().splitlines():
        with contextlib.suppress(json.JSONDecodeError):
            rows.append(json.loads(line))
    return rows


def journaled(mutant: dict, earlier: dict[str, dict]) -> dict | None:
    """The journaled row for a mutant this run makes, or None when it is missing or describes another mutant.

    An id alone can outlive its mutant, since occurrences renumber once the source changes, so the mutated line and
    the covering tests must match too.
    """
    row = earlier.get(mutant_id(mutant))
    if row is None or {k: v for k, v in row.items() if k not in ("killers", "crashed", "timed_out")} != mutant:
        return None
    return row


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changed_lines(base: str, paths: list[str]) -> dict[str, set[int]]:
    """The Python lines under `paths` that differ from `base` in the working tree, untracked files whole, each
    keyed by its path from the working directory, also when the sources sit above it."""
    changed, current = defaultdict(set), None
    top = git("rev-parse", "--show-cdup").strip()  # the diff names paths from the repo root; this leads there
    for line in git("diff", "-U0", "--no-relative", "--no-color", base, "--", *paths).splitlines():
        if line.startswith("+++ "):
            deleted = not line.startswith("+++ b/")
            current = None if deleted else os.path.relpath(os.path.join(top, line[6:]))
        elif line.startswith("@@") and current and current.endswith(".py"):
            new = line.split()[2].lstrip("+").split(",")
            start, count = int(new[0]), int(new[1]) if len(new) > 1 else 1
            changed[current].update(range(start, start + count))
    for path in git("ls-files", "--others", "--exclude-standard", "--", *paths).splitlines():
        if path.endswith(".py"):
            changed[path].update(range(1, len(Path(path).read_text().splitlines()) + 1))
    return {path: lines for path, lines in changed.items() if lines}


def first_difference(source: str, mutated: str) -> str:
    """The first line the mutant changes, stripped; a mutant can add or drop lines, so line numbers can't pick it."""
    pairs = zip(source.splitlines(), mutated.splitlines() + [""] * len(source.splitlines()))
    return next((new.strip() for old, new in pairs if old != new), "")


def survivors(planned: list[Mutant], pytest_args: list[str], timeout: float | None, workers: int,
              log=print) -> dict:  # fmt: skip
    """Run each planned mutant, stopping at its first failing test, and report the ones no test notices."""
    limit = 0.0
    if planned:  # with no node ids, the baseline would run the whole suite
        limit = check_baseline(covering_tests(planned), pytest_args, timeout)
    outcomes = defaultdict(list)
    for mutant, outcome in zip(planned, run_mutants(planned, pytest_args, limit, workers, every_killer=False)):
        row = mutant.row()
        kind = {"timed_out": "timeouts"}.get(outcome.kind, outcome.kind)
        if kind == "survived" and is_string(row):
            kind = "survived_strings"
        outcomes[kind].append(row)
        log(f"{mutant_id(row)} {kind}")
    tried = len(outcomes["killed"]) + sum(len(outcomes[kind]) for kind in ("survived", "survived_strings", "timeouts"))
    return (
        {"mutants": len(planned)}
        | {kind: len(outcomes[kind]) for kind in ("killed", "survived", "timeouts", "crashed")}
        | {"score": len(outcomes["killed"]) / tried if tried else None}  # a crash is no test's miss, so it isn't tried
        | {"survivors": outcomes["survived"], "survived_strings": outcomes["survived_strings"]}
    )


def is_string(row: dict) -> bool:
    """A changed string survives most often as an equivalent mutant (a message nobody reads), so it is listed apart."""
    return row["operator"] == "thin/ReplaceString"


def mutant_id(row: dict) -> str:
    return row.get("id") or f"{row['module']}:{row['line']} {row['operator']}#{row['occurrence']}"


def verdict(matrix: dict) -> dict:
    """Sort each selected test into keep, redundant (others kill all it kills), or kills-nothing.

    Tests outside the selection were mutated only where they overlap it, so they are always kept.
    """
    rows, selected = matrix["mutants"], set(matrix["selected"])
    kills = defaultdict(set)
    for row in rows:
        for test in row["covering"]:
            kills.setdefault(test, set())
        for test in row["killers"]:
            kills[test].add(mutant_id(row))
    killing = {test: ids for test, ids in kills.items() if ids}
    others = {test for test in killing if test not in selected}
    already = frozenset().union(*(killing[test] for test in others))
    keep = others | set(greedy_cover({t: ids for t, ids in killing.items() if t in selected}, already))
    tests = {}
    for test in sorted(selected & set(kills)):
        mine = kills[test]
        if not mine:
            tests[test] = {"verdict": "kills-nothing", "kills": 0}
            continue
        unique = sorted(m for m in mine if all(m not in kills[o] for o in killing if o != test))
        entry = {"verdict": "keep" if test in keep else "redundant", "kills": len(mine), "unique": unique}
        if test not in keep:
            over = [o for o in sorted(keep) if mine <= kills[o]]
            entry["subsumed_by"] = over[0] if over else None
        tests[test] = entry
    survived = {False: [], True: []}
    for row in sorted(rows, key=mutant_id):
        if not row["killers"]:
            survived[is_string(row)].append(mutant_id(row))
    return {"mutants": len(rows), "survived": survived[False], "survived_strings": survived[True],
            "minimal": sorted(keep & selected), "tests": tests}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find redundant tests for compost:thin.")
    sub = parser.add_subparsers(dest="command", required=True)
    lead = sub.add_parser("candidates", help="tests whose covered lines equal, or sit inside, another test's")
    lead.add_argument("contexts", help="coverage json --show-contexts output")
    run = sub.add_parser("matrix", help="the full kill matrix over the lines the chosen tests cover")
    run.add_argument("contexts")
    chosen = run.add_mutually_exclusive_group()
    chosen.add_argument("--only", help="a candidates JSON; mutate only lines its candidates cover")
    chosen.add_argument("--tests", nargs="+", help="node ids; mutate only lines these tests cover")
    run.add_argument("--pytest-args", default="-q -p no:cacheprovider", help="add --no-cov under a coverage gate")
    run.add_argument("--timeout", type=float, help="seconds per mutant's test run; default 10x the baseline's")
    run.add_argument("--workers", type=int, default=os.cpu_count(), help="mutants run side by side")
    run.add_argument("--operators", choices=["all", "stock"], default="all",
                     help="stock: cosmic-ray's only, without thin's own (thin/...), to compare with a stock run")  # fmt: skip
    run.add_argument("--resume", metavar="JSONL",
                     help=f"a killed run's {JOURNAL}: skip the mutants it holds, rerun any no longer listed")  # fmt: skip
    judge = sub.add_parser("verdict", help="keep, redundant, or kills-nothing for every test in a matrix")
    judge.add_argument("matrix")
    diff = sub.add_parser(
        "survivors",
        help="the mutants on lines changed since --base that no test notices; exits 1 when any survive or time out, "
        "2 on a failed baseline, 3 when changed lines made no mutant",
    )
    diff.add_argument("contexts")
    diff.add_argument("--base", required=True, help="the commit the branch started from")
    diff.add_argument("--paths", nargs="+", required=True, help="the source directories or files to mutate")
    for flag in ("--pytest-args", "--timeout", "--workers"):
        action = next(a for a in run._actions if flag in a.option_strings)
        diff.add_argument(flag, type=cast(Any, action.type), default=action.default, help=action.help)
    diff.add_argument(
        "--operators", choices=["all", "stock"], default="all", help=run._option_string_actions["--operators"].help
    )
    args = parser.parse_args(argv)

    if args.command == "candidates":
        result = candidates(json.loads(Path(args.contexts).read_text()))
    elif args.command == "survivors":
        try:
            changed = changed_lines(args.base, args.paths)
            planned = plan_survivors(json.loads(Path(args.contexts).read_text()), changed, args.operators == "all")
            result = {"changed_lines": sum(map(len, changed.values()))} | survivors(
                planned,
                shlex.split(args.pytest_args),
                args.timeout,
                args.workers,
                log=lambda line: print(line, file=sys.stderr, flush=True),
            )
        except BaselineError as error:
            print(f"thin: baseline failed: {error}", file=sys.stderr)
            return 2
        except subprocess.CalledProcessError as error:  # a bad --base must not read as "nothing changed"
            print(f"thin: git failed: {error.stderr.strip()}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=1))
        if result["changed_lines"] and not result["mutants"]:
            print(f"thin: {result['changed_lines']} changed lines made no mutant: comments only, or --paths "
                  "misses the changed code", file=sys.stderr)  # fmt: skip
            return 3
        return 1 if result["survived"] or result["timeouts"] else 0
    elif args.command == "matrix":
        only = json.loads(Path(args.only).read_text())["candidates"] if args.only else args.tests
        journal = Path(args.resume) if args.resume else Path(args.contexts).with_name(JOURNAL)
        if args.resume and not journal.exists():
            print(f"thin: no journal at {journal} to resume", file=sys.stderr)
            return 2
        if not args.resume and journal.exists() and journal.stat().st_size:  # a fresh run would empty it
            print(f"thin: {journal} holds a killed run's rows: rerun with --resume {journal} to keep them, "
                  "or delete it to start over", file=sys.stderr)  # fmt: skip
            return 2
        selected, planned = plan_matrix(json.loads(Path(args.contexts).read_text()), only, args.operators == "all")
        try:
            result = kill_matrix(
                selected,
                planned,
                shlex.split(args.pytest_args),
                args.timeout,
                args.workers,
                log=lambda line: print(line, file=sys.stderr, flush=True),
                journal=journal,
                resume=read_journal(journal) if args.resume else [],
            )
        except BaselineError as error:
            print(f"thin: baseline failed: {error}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=1))
        journal.unlink(missing_ok=True)  # the run finished and its rows are out: a journal left means a run died
        stamp_path(journal).unlink(missing_ok=True)
        return 0
    else:
        result = verdict(json.loads(Path(args.matrix).read_text()))
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
