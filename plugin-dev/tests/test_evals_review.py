# ABOUTME: Live evals for the review Jev tools (canon-pick, locate) against labeled cases in compost-evals (COMPOST_EVALS).
# ABOUTME: Marked jev, so they only run with `pytest -m jev`; each prints its measurements and asserts a floor.
import asyncio
import json

import jev
import pytest
from conftest import evals_dir
from jevtools import review

pytestmark = pytest.mark.jev


def cases(name: str) -> list[dict]:
    return json.loads((evals_dir() / f"{name}.json").read_text())["cases"]


def run(name: str, payload: dict) -> dict:
    result = asyncio.run(jev.run(name, payload))
    print(f"{name}: {result['jev']['input_tokens']} input tokens")
    return result


def test_canon_pick_loads_the_essays_a_reviewer_needs():
    labeled = cases("canon-pick")
    picked_total = relevant_picked = relevant_total = quiet = negatives = 0
    for case in labeled:
        result = run("canon-pick", {"summary": case["summary"]})
        picked = {pick["essay"].removesuffix(".md") for pick in result["essays"]}
        relevant = set(case["relevant"])
        top = list(result["probabilities"].items())[:4]
        print(f"want {sorted(relevant)} got {sorted(picked)} top {top}")
        picked_total += len(picked)
        relevant_picked += len(picked & relevant)
        relevant_total += len(relevant)
        if not relevant:
            negatives += 1
            quiet += not picked
    precision = relevant_picked / max(picked_total, 1)
    recall = relevant_picked / relevant_total
    print(
        f"precision {precision:.2f}; recall {recall:.2f}; negatives with no pick {quiet}/{negatives} at {review.CANON_PICK}"
    )
    assert precision >= 0.5
    assert recall >= 0.5


def test_locate_anchors_claims_and_spots_absent_ones():
    labeled = cases("locate")
    queries = [{key: case[key] for key in ("claim", "file", "start", "end") if key in case} for case in labeled]
    located = run("locate", {"repo": str(evals_dir()), "queries": queries})["locations"]
    positives = [(case, got) for case, got in zip(labeled, located, strict=True) if case["lines"]]
    negatives = [(case, got) for case, got in zip(labeled, located, strict=True) if not case["lines"]]
    for case, got in zip(labeled, located, strict=True):
        hit = got["line"] in case["lines"]
        print(
            f"want {case['lines']} got {got['line']} hit={hit} p={got['probability']:.2f} exists={got['exists']:.2f}  "
            f"{case['claim'][:60]}"
        )
    anchored = sum(got["line"] in case["lines"] for case, got in positives)
    found = sum(got["found"] for _, got in positives)
    absent = sum(not got["found"] for _, got in negatives)
    print(
        f"anchored {anchored}/{len(positives)}; found {found}/{len(positives)}; "
        f"absent called absent {absent}/{len(negatives)} at {review.FOUND}"
    )
    assert anchored / len(positives) >= 0.85
    assert absent / len(negatives) >= 0.85
