#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: compost:experiment's preregistration: `check` refuses a prereg.toml that is incomplete, unpinned, or uncommitted,
# ABOUTME: or whose prediction lists no basis, its scorer no checked decoys, its judge no rule, or its bars can't judge
# ABOUTME: a sample of the scorer's output;
# ABOUTME: `score` judges a run's results JSON by the bars as committed at registration, so later edits can't move them.
from __future__ import annotations

import argparse
import json
import operator
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from statistics import mean
from typing import TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent))

from casetools.at_commit import FULL_SHA

TEXT_FIELDS = ("question", "hypothesis", "prediction", "scorer", "stop", "budget")
OPS = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "==": operator.eq}
AGGREGATES = {"mean": mean, "sum": sum, "min": min, "max": max}
BARE_UNCHECKED = re.compile(r"unchecked\W*(why|todo|tbd|<[^<>]*>)?\W*", re.IGNORECASE)
BARE_NONE = re.compile(r"none\W*", re.IGNORECASE)
NONE_REASON = re.compile(r"none\s*:\s*\S.*", re.IGNORECASE | re.DOTALL)
TEMPLATE = Path(__file__).resolve().parent.parent / "skills" / "experiment" / "references" / "prereg-template.toml"
PASS, MISS, MALFORMED = 0, 1, 2


class Refused(Exception):
    """A preregistration or results file the experiment can't be judged by; the message says why."""


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def problems(prereg: dict, *, current: bool = True) -> list[str]:
    """Every way `prereg` falls short of a registration, as one line each; empty when it is complete.

    `current=False` judges a file registered before `[[basis]]`, checked `[[decoys]]` and `judge` were asked for, as
    `score` must."""
    found = [
        f"missing {name}: say it in words before the run"
        for name in TEXT_FIELDS
        if not str(prereg.get(name, "")).strip()
    ]
    decision = prereg.get("decision")
    if not isinstance(decision, dict) or not all(str(decision.get(side, "")).strip() for side in ("pass", "miss")):
        found.append("missing decision.pass or decision.miss: what happens on each outcome")
    subject = prereg.get("subject")
    if not isinstance(subject, dict) or not str(subject.get("repo", "")).strip():
        found.append("missing subject.repo")
    if not isinstance(subject, dict) or not FULL_SHA.fullmatch(str(subject.get("ref", ""))):
        found.append("subject.ref must be the full 40-character SHA under test, not a branch or short SHA")
    if not isinstance(prereg.get("arms"), dict) or not prereg["arms"]:
        found.append("missing arms: name each arm and what it runs")
    controls = prereg.get("controls")
    if not isinstance(controls, list) or not controls:
        found.append('missing controls: list them, or one entry "none: <why>"')
    if not isinstance(prereg.get("sets"), dict):
        found.append("missing sets: list the members of every counted set, or an empty [sets] table")
    n = prereg.get("n")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        found.append("n must be a whole number of runs, 1 or more")
    bars = prereg.get("bars")
    if not isinstance(bars, list) or not bars:
        found.append("missing bars: at least one [[bars]] with metric, op and value")
    sets = prereg["sets"] if isinstance(prereg.get("sets"), dict) else {}
    for index, bar in enumerate(bars if isinstance(bars, list) else []):
        found.extend(f"bars[{index}]: {line}" for line in bar_problems(bar))
        if isinstance(bar, dict) and "set" in bar and not isinstance(sets.get(bar["set"]), list):
            found.append(f"bars[{index}]: set {bar['set']!r} is not a list in [sets]")
    if current:
        found.extend(basis_problems(prereg.get("basis")))
        found.extend(decoy_problems(prereg.get("decoys")))
        judge = prereg.get("judge")
        if not isinstance(judge, str) or not judge.strip() or BARE_NONE.fullmatch(judge.strip()):
            found.append(
                'missing judge: the rule a reader or judge model scores by, or "none: <why>" when no one reads'
            )
    found.extend(f"{where} still holds the template placeholder {hole}" for where, hole in placeholders(prereg))
    return found


def basis_problems(basis: object) -> list[str]:
    """What is missing from the claims the prediction rests on, each with the evidence read for it or `unchecked:` and the reason."""
    if isinstance(basis, dict):
        return ["basis must be [[basis]] entries, an array of tables, not one [basis] table"]
    if not isinstance(basis, list) or not basis:
        return ["missing basis: at least one [[basis]] with the claim the prediction rests on and its evidence"]
    found = []
    for index, entry in enumerate(basis):
        if not isinstance(entry, dict):
            found.append(f"basis[{index}]: must be a table")
            continue
        found.extend(evidenced(f"basis[{index}]", entry, "claim"))
    return found


def decoy_problems(decoys: object) -> list[str]:
    """What is missing from the inputs the scorer must reject: each a `[[decoys]]` table with the evidence that showed it
    false, or `unchecked:` and the reason, unless the one entry is `"none: <why>"`."""
    missing = 'missing decoys: inputs the scorer must reject or score low, or one entry "none: <why>"'
    if not isinstance(decoys, list) or not decoys or all(isinstance(d, str) and not d.strip() for d in decoys):
        return [missing]
    if len(decoys) == 1 and isinstance(decoys[0], str) and NONE_REASON.fullmatch(decoys[0].strip()):
        return []
    found = []
    for index, entry in enumerate(decoys):
        if not isinstance(entry, dict):
            found.append(
                f'decoys[{index}]: a decoy is a [[decoys]] table with decoy and evidence, or the one entry "none: <why>"'
            )
            continue
        found.extend(evidenced(f"decoys[{index}]", entry, "decoy"))
    return found


def evidenced(where: str, entry: dict, subject: str) -> list[str]:
    """What `entry` lacks of its `subject` and the evidence read for it, or `unchecked:` and the reason."""
    found = []
    for key in (subject, "evidence"):
        if key in entry and not isinstance(entry[key], str):
            found.append(f"{where}: {key} must be a string")
        elif not str(entry.get(key, "")).strip():
            found.append(f"{where}: missing {key}")
    if isinstance(entry.get("evidence"), str) and BARE_UNCHECKED.fullmatch(entry["evidence"].strip()):
        found.append(f"{where}: unchecked evidence needs its reason in words after unchecked:")
    return found


def placeholders(value: object, where: str = "") -> list[tuple[str, str]]:
    """Every `<...>` placeholder left from the template, with the field that holds it."""
    if isinstance(value, dict):
        return [hole for key, item in value.items() for hole in placeholders(item, f"{where}.{key}".lstrip("."))]
    if isinstance(value, list):
        return [hole for index, item in enumerate(value) for hole in placeholders(item, f"{where}[{index}]")]
    holes = template_placeholders()
    found = [hole for hole in re.findall(r"<[^<>]+>", value) if hole in holes] if isinstance(value, str) else []
    return [(where, found[0])] if found else []


def template_placeholders() -> set[str]:
    """The `<...>` placeholders the template's values hold; a comment's bracketed word is not one, nor a redirect."""

    def strings(value: object) -> list[str]:
        if isinstance(value, dict):
            return [text for item in value.values() for text in strings(item)]
        if isinstance(value, list):
            return [text for item in value for text in strings(item)]
        return [value] if isinstance(value, str) else []

    return {hole for text in strings(tomllib.loads(TEMPLATE.read_text())) for hole in re.findall(r"<[^<>]+>", text)}


def bar_problems(bar: object) -> list[str]:
    if not isinstance(bar, dict):
        return ["must be a table"]
    found = []
    if not str(bar.get("metric", "")).strip():
        found.append("missing metric")
    if bar.get("op") not in OPS:
        found.append(f"op must be one of {' '.join(OPS)}")
    if not is_number(bar.get("value")):
        found.append("value must be a number")
    if "aggregate" in bar and bar["aggregate"] not in {"each", *AGGREGATES}:
        found.append(f"aggregate must be one of each {' '.join(AGGREGATES)}")
    return found


def parse(text: str, where: str, *, current: bool = True) -> dict:
    try:
        prereg = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise Refused(f"{where} is not valid TOML: {error}") from None
    if found := problems(prereg, current=current):
        raise Refused("\n".join([f"{where} is not a complete preregistration:", *(f"  - {line}" for line in found)]))
    return prereg


def located(path: Path) -> tuple[Path, str]:
    """The git top level holding `path`, and `path` relative to it."""
    path = path.resolve()
    top = git(path.parent, "rev-parse", "--show-toplevel")
    if top.returncode:
        raise Refused(f"{path} is not in a git repo; commit the preregistration before running")
    root = Path(top.stdout.strip())
    return root, path.relative_to(root).as_posix()


def registration(path: Path) -> str:
    """The last commit to `path`: the registration, once the file is clean. Commits after the run starts are amendments."""
    root, rel = located(path)
    last = git(root, "log", "-1", "--format=%H", "--", rel).stdout.strip()
    if not last:
        raise Refused(f"{rel} is not committed; commit it before running")
    return last


def read(path: Path) -> str:
    try:
        return path.read_text()
    except OSError as error:
        raise Refused(f"can't read {path}: {error}") from None


def check(path: Path, subject_repo: Path, sample: Path | None = None) -> str:
    """Refuses an incomplete, unpinned, or uncommitted preregistration, or one that lists no basis or decoys; returns its registration commit.

    `sample` is invented results in the scorer's shape; each bar must be able to judge it, as `score` will."""
    prereg = parse(read(path), str(path))
    if sample is not None:
        sample_problems(prereg, load_results(sample))
    root, rel = located(path)
    if git(root, "status", "--porcelain", "--", rel).stdout.strip():
        raise Refused(f"{rel} has uncommitted changes; commit it before running")
    ref = prereg["subject"]["ref"]
    if git(subject_repo, "cat-file", "-e", f"{ref}^{{commit}}").returncode:
        raise Refused(f"subject.ref {ref} is not a commit in {subject_repo}")
    return registration(path)


def sample_problems(prereg: dict, results: dict) -> None:
    """Refuses invented results that `score` would refuse: a bar's metric missing, or a shape its aggregate can't
    judge. Whether the invented numbers clear the bars is not asked."""
    for bar in prereg["bars"]:
        measured(bar, results["metrics"], prereg["n"])


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def load_results(path: Path) -> dict:
    """The results JSON, refused (exit 2, never a MISS) when it is unreadable or a metric isn't a number or a list of them."""
    try:
        results = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise Refused(f"INVALID: can't read results {path}: {error}") from None
    if not isinstance(results, dict) or not isinstance(results.get("metrics"), dict):
        raise Refused(f'INVALID: {path} must be an object with a "metrics" object')
    for name, value in results["metrics"].items():
        if not (is_number(value) or (isinstance(value, list) and value and all(map(is_number, value)))):
            raise Refused(f"INVALID: metric {name} must be a number or a non-empty list of numbers, not {value!r}")
    return results


def judge(bar: dict, values: list[float] | float, n: int) -> tuple[bool, float, str]:
    """Whether `values` clears `bar`, the number compared, and how it was reduced from the runs."""
    aggregate = bar.get("aggregate")
    if isinstance(values, list):
        if aggregate is None:
            raise Refused(f"{bar['metric']} has one value per run, but its bar names no aggregate")
        if len(values) != n:
            raise Refused(f"{bar['metric']} has {len(values)} values, but {n} runs were registered")
        if aggregate == "each":
            worst = min(values) if bar["op"] in (">=", ">") else max(values)
            return all(OPS[bar["op"]](value, bar["value"]) for value in values), worst, "each"
        return OPS[bar["op"]](got := AGGREGATES[aggregate](values), bar["value"]), got, aggregate
    if aggregate is not None and n > 1:
        raise Refused(f"{bar['metric']} has one value, but its bar asks for the {aggregate} of {n} runs")
    return OPS[bar["op"]](values, bar["value"]), values, "value"


def measured(bar: dict, metrics: dict, n: int) -> tuple[bool, float, str]:
    """`judge` on the bar's metric from a results JSON, refused when the results don't have it."""
    if bar["metric"] not in metrics:
        raise Refused(f"INVALID: the results have no {bar['metric']}")
    return judge(bar, metrics[bar["metric"]], n)


def score(path: Path, results: dict, registered: str, out: TextIO) -> int:
    """Prints PASS or MISS per registered bar and overall; returns the exit code."""
    root, rel = located(path)
    if not FULL_SHA.fullmatch(registered):
        raise Refused(f"--registered must be the full 40-character commit check printed, not {registered!r}")
    shown = git(root, "show", f"{registered}:{rel}")
    if shown.returncode:
        raise Refused(f"{rel} is not in commit {registered}")
    prereg = parse(shown.stdout, f"{rel} at {registered[:12]}", current=False)
    if results.get("ref") != prereg["subject"]["ref"]:
        raise Refused(f"INVALID: the run used ref {results.get('ref')}, not the registered {prereg['subject']['ref']}")
    if results.get("n") != prereg["n"]:
        raise Refused(f"INVALID: the run has n={results.get('n')}, not the registered n={prereg['n']}")
    metrics = results["metrics"]
    passed = True
    for bar in prereg["bars"]:
        ok, got, how = measured(bar, metrics, prereg["n"])
        passed &= ok
        of = f" of {len(prereg['sets'][bar['set']])} in {bar['set']}" if "set" in bar else ""
        print(f"{'PASS' if ok else 'MISS'}  {bar['metric']} ({how}) {got:g} {bar['op']} {bar['value']:g}{of}", file=out)
    if not path.is_file() or path.read_text() != shown.stdout:
        print(
            f"amended after registration: judged by the bars at {registered[:12]}, not the file as it stands", file=out
        )
    print(f"VERDICT: {'PASS' if passed else 'MISS'}", file=out)
    return PASS if passed else MISS


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    parser = argparse.ArgumentParser(prog="prereg.py")
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser(
        "check", help="refuse an incomplete, unpinned, or uncommitted prereg.toml, or one that lists no basis"
    )
    checking.add_argument("prereg", type=Path)
    checking.add_argument("--subject-repo", type=Path, required=True, help="a checkout that must hold subject.ref")
    checking.add_argument(
        "--sample", type=Path, help="the scorer's output on invented results, judged by the bars as score will"
    )
    scoring = commands.add_parser("score", help="judge a results JSON by the registered bars")
    scoring.add_argument("prereg", type=Path)
    scoring.add_argument(
        "--results", type=Path, required=True, help='{"ref": SHA, "n": N, "metrics": {name: number or per-run list}}'
    )
    scoring.add_argument("--registered", required=True, help="the commit `check` printed before the run")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            print(
                f"registered at {check(args.prereg, args.subject_repo, args.sample)}; record it and pass it to score",
                file=out,
            )
            return PASS
        return score(args.prereg, load_results(args.results), args.registered, out)
    except Refused as refusal:
        print(refusal, file=out)
        return MALFORMED


if __name__ == "__main__":
    sys.exit(main())
