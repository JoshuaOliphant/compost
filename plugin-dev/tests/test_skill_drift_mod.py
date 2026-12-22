# ABOUTME: Runs compost's hooks module engine tests (skill-drift, architecture-review) and validation from pytest, so CI's one test command covers them.
# ABOUTME: Also checks the judgments file stays plain JSON, every skill fits the hook's SKILL_CHARS, and it reads the variables and option jevtools.core reads.
import os
import re
import shutil
import subprocess

import pytest
from conftest import PLUGIN_ROOT, skill_drift_judgments, skill_drift_step_questions
from jevtools import core

# What `claude plugin test` prints where settings or a policy turn hooks modules off, as in cloud sessions.
HOOKS_OFF = "hooks modules are turned off here"
needs_claude = pytest.mark.skipif(
    shutil.which("claude") is None and not os.environ.get("CI"),
    reason="the claude CLI runs the hooks module's tests; CI installs it, so there a missing CLI fails instead",
)


def test_judgments_are_plain_json_with_a_threshold_per_question():
    judgments = skill_drift_judgments()
    asked = {**judgments["turn"], **judgments["next_message"]}
    assert set(asked) == set(judgments["thresholds"]) == {"deviated", "missing_guidance", "corrected"}
    assert all(f"{{{slot}}}" in judgments["step"] for slot in ("n", "title", "body"))


def test_the_live_eval_asks_the_step_questions_the_hook_asks():
    """tests/skill-drift.test.ts pins the hook's step 2 question on this same skill text; this pins the eval's copy."""
    stepped = "# Verify\n\n1. **Read the issue.** Find the tracker and read its acceptance criteria.\n\n"
    stepped += "2. **Run the gates.** Run `uv run pytest`\n   and record its output."
    asked = skill_drift_step_questions(stepped)
    assert list(asked) == ["missing_guidance", "step 1", "step 2"]
    assert (
        'step 2 of that skill, "Run the gates", which begins: Run `uv run pytest` and record its output.'
        in asked["step 2"]
    )
    assert skill_drift_step_questions("no numbered steps here") == {"missing_guidance": asked["missing_guidance"]}
    picking_up = skill_drift_step_questions(
        stepped + "\n\n## Picking up\n\n1. **Read the trail.** Find the status comment."
    )
    assert list(picking_up) == ["missing_guidance", "step 1", "step 2", "step 3"]
    assert 'step 1 of that skill, "Read the trail"' in picking_up["step 3"]


def test_the_hook_reads_the_variables_and_option_core_reads():
    """tests/jev-servers.ts holds what the hook and core.py decide from these; no row can name where they come from."""
    source = (PLUGIN_ROOT / "hooks" / "skill-drift.ts").read_text()
    for variable in (core.BASE_URL_VAR, core.MODEL_VAR):
        assert f"$.env.get('{variable}')" in source
    assert f"const KEY_OPTION = '{core.OPTION}'" in source


def test_every_compost_skill_reaches_jev_whole():
    """A skill cut short is judged on part of its steps: a skipped step 11 is missing, not a deviation."""
    source = (PLUGIN_ROOT / "hooks" / "skill-drift.ts").read_text()
    limit = int(re.search(r"^const SKILL_CHARS = (\d+)$", source, re.MULTILINE).group(1))
    # What skill.prompt hands the hook: a "Base directory for this skill: <path>" line, then the body.
    header = (
        len("Base directory for this skill: ")
        + len("/Users/someone/.claude/plugins/cache/compost/compost/9.99.0/skills/")
        + 40
    )
    longest = max(
        (len(path.read_text()) + header, path.parent.name) for path in (PLUGIN_ROOT / "skills").glob("*/SKILL.md")
    )
    assert longest[0] <= limit, f"{longest[1]} is {longest[0]} chars with its header; SKILL_CHARS is {limit}"


@needs_claude
@pytest.mark.parametrize("command", ["validate", "test"])
def test_the_hooks_module_validates_and_passes_its_engine_tests(command):
    result = subprocess.run(
        ["claude", "plugin", command, str(PLUGIN_ROOT)], capture_output=True, text=True, check=False
    )
    said = result.stdout + result.stderr
    if command == "test" and result.returncode and HOOKS_OFF in said and not os.environ.get("CI"):
        pytest.skip("hooks modules are turned off in this Claude Code; CI runs them, so there this fails instead")
    assert result.returncode == 0, said
    if command == "validate":  # the plugin directory's checks: no TypeScript warning and no finding
        assert re.findall(r"error TS\d+.*", result.stdout) == []
        assert re.findall(r"\(([A-Z][A-Z_]{3,})\)", result.stdout) == []
