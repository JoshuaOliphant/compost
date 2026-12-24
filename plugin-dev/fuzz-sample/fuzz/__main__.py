"""python -m fuzz: --minutes N [--known FILE] | --replay CASE | --prove"""

import argparse
import json
import os
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from fuzz.bugs import BUGS
from fuzz.hunt import ROOT, hunt, seen
from fuzz.play import play
from fuzz.run import Main, load

KEPT = ROOT / "fuzz" / "cases"
REPORT = ROOT / "fuzz-report"
NEEDED = [
    "add",
    "edit",
    "rm",
    "restore",
    "list",
    "export",
    "two at once",
    "days pass",
    "an older notebook",
]
NEEDED += [f"merge {how}" for how in ("new", "same", "again", "older", "newer", "both changed")]
NEEDED += [f"{how} {at}" for how in ("full", "kill") for at in ("while writing", "between files")]


def kept(main: Main) -> tuple[set[str], list[str]]:
    """The names of the open cases, and what is news about any kept case."""
    names, news = set(), []
    cases = [json.loads(p.read_text()) for p in sorted(KEPT.glob("*.json"))]
    names = {c["name"] for c in cases if c["status"] == "open"}
    for case in cases:
        failed = play(main, case["steps"]).failed.keys()
        if case["status"] == "open" and case["name"] not in failed:
            news.append(f"{case['name']} (issue {case['issue']}) no longer breaks")
        if case["status"] == "fixed" and case["name"] in failed:
            news.append(f"{case['name']} (issue {case['issue']}) is back")
            names.add(case["name"])
        news += [f"the case of issue {case['issue']} breaks another way: {n}" for n in failed - names
                 if n != case["name"]]  # fmt: skip
    return names, news


def pursue(minutes: float, known: set[str]) -> int:
    main = load(ROOT)
    names, news = kept(main)
    start = int(time.time())
    found, did = {}, Counter()
    with ProcessPoolExecutor() as pool:
        jobs = [
            pool.submit(hunt, start + i * 10**6, known | names, minutes)
            for i in range(os.cpu_count() or 1)
        ]
        for job in jobs:
            cases, counts = job.result()
            found |= cases
            did += counts
    REPORT.mkdir(exist_ok=True)
    for name, steps in found.items():
        path = REPORT / f"{'-'.join(name.replace(':', '').replace(',', '').split())}.json"
        path.write_text(
            json.dumps({"name": name, "issue": 0, "status": "open", "steps": steps}, indent=1)
        )
        news.append(f"new: {name}\n  {path}")
    print("\n".join([*news, f"from seed {start}: {dict(did.most_common())}"]))
    if missing := [n for n in NEEDED if not did[n]]:
        print(f"did too little; never happened: {', '.join(missing)}")
        return 2
    return 1 if news else 0


def prove() -> int:
    known, _ = kept(load(ROOT))
    with ProcessPoolExecutor() as pool:
        unseen = 0
        for bug, (count, name) in zip(
            BUGS, pool.map(partial(seen, known=known), BUGS), strict=True
        ):
            unseen += not count
            print(
                f"{f'seen after {count:4}' if count else 'NOT SEEN       '}  {bug[0]}  ({name})",
                flush=True,
            )
    print(f"{len(BUGS)} planted, {len(BUGS) - unseen} seen")
    return 2 if unseen else 0


def replay(path: Path) -> int:
    player = play(load(ROOT), json.loads(path.read_text())["steps"])
    print(
        "\n".join(player.log),
        *(f"BROKE {n}\n  {why}" for n, why in player.failed.items()),
        sep="\n",
    )
    return 1 if player.failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m fuzz", description=__doc__)
    parser.add_argument("--minutes", type=float, default=1)
    parser.add_argument("--known", type=Path, help="names already filed, one on a line")
    parser.add_argument("--replay", type=Path, help="play one case and show each step's output")
    parser.add_argument("--prove", action="store_true", help="see every planted bug")
    args = parser.parse_args()
    if args.prove:
        return prove()
    if args.replay:
        return replay(args.replay)
    lines = args.known.read_text().splitlines() if args.known else []
    return pursue(args.minutes, {line.strip().removeprefix("Fuzz: ") for line in lines})


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
