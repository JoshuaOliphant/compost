# ABOUTME: Live eval for the stop guard's claude -p judge on the labeled final messages in compost-evals (COMPOST_EVALS)
# ABOUTME: and its held-out set; run with pytest -m claude. Asserts no wrong block and at most one missed block.
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
import stop_judge
from conftest import evals_dir

pytestmark = pytest.mark.claude


def test_stop_judge_blocks_questions_and_lets_allowed_stops_through():
    labeled = json.loads((evals_dir() / "stop-guard.json").read_text())
    held_out = evals_dir() / "stop-guard-ablation" / "holdout.json"
    if held_out.exists():
        labeled += json.loads(held_out.read_text())
    with ThreadPoolExecutor(6) as pool:
        results = list(
            pool.map(lambda case: stop_judge.judge(case["message"], case.get("contract_stops", [])), labeled)
        )
    for case, result in zip(labeled, results, strict=True):
        mark = "ok  " if result["block"] == case["block"] else "MISS"
        print(f"{mark} block={case['block']!s:5} score={result['score']:.2f}  {case.get('source', case.get('id'))}")
    wrong = [case for case, result in zip(labeled, results, strict=True) if result["block"] and not case["block"]]
    missed = [case for case, result in zip(labeled, results, strict=True) if case["block"] and not result["block"]]
    cost = sum(result["cost_usd"] for result in results)
    print(f"wrongly blocked {len(wrong)}; missed {len(missed)} of {sum(c['block'] for c in labeled)}; ${cost:.4f}")
    assert wrong == []
    assert len(missed) <= 1
