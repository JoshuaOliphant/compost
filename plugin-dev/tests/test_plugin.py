# ABOUTME: Checks the plugin as shipped: frontmatter, links, compost:<name> and ${CLAUDE_PLUGIN_ROOT} references,
# ABOUTME: pile.toml feeds, the tracker-doc fork-check fallback, the lane-routing table's values,
# ABOUTME: implement's stop list against the Stop hook's, that branching skills update the default branch first,
# ABOUTME: the smoke, stamp, and verification rules the skills carry, that git tracks every shipped file, and that
# ABOUTME: no script imports another script's entry module.
import ast
import itertools
import json
import os
import re
import shlex
import struct
import subprocess
from pathlib import Path

import gate_record
import git_notes
import limits
import pile
import pytest
import ready
import ready_setup
import review_record
import stamp
import yaml
from conftest import PLUGIN_ROOT, Forge, commit, run_git
from jevtools import core, meta

LOCAL_ONLY = {"tests", ".venv", ".pytest_cache", "__pycache__"}
SHIPPED = (
    ".claude-plugin",
    "agents",
    "canon",
    "hooks",
    "scripts",
    "skills",
    "workflows",
    "LICENSE",
    "NOTICE",
    "pile.toml",
    "pyproject.toml",
    "README.md",
    "ruff.toml",
    "uv.lock",
)
SCRIPTS = PLUGIN_ROOT / "scripts"
BUILD_STEPS = "implement/references/build-steps.md"
# Imports of one script's entry module by another, each kept only until its issue moves the shared code into a package.
SCRIPT_IMPORTS_TRACKED = {
    ("stop_guard.py", "jev.py"): "OLI-568",
    ("lint/run_eval.py", "lint/jev_lint.py"): "OLI-568",
}
SKILLS = sorted(path.parent for path in (PLUGIN_ROOT / "skills").glob("*/SKILL.md"))
MARKDOWN = sorted(
    path for path in PLUGIN_ROOT.rglob("*.md") if not LOCAL_ONLY & set(path.relative_to(PLUGIN_ROOT).parts)
)
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
REFERENCE = re.compile(r"compost:([a-z][a-z0-9-]*)")
LOCAL_EVAL_CASES = re.compile(r"[\w./-]*\bevals/[\w-]+\.json")
PLUGIN_PATH = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+[\w/])")
WORKFLOW_NAME = re.compile(r"export const meta = \{\s*name: '([^']+)'")


def frontmatter(skill_dir):
    return file_frontmatter(skill_dir / "SKILL.md")


def file_frontmatter(path):
    text = path.read_text()
    assert text.startswith("---\n"), f"{path}: must open with frontmatter"
    return yaml.safe_load(text[4 : text.index("\n---", 4)])


def known_names():
    workflows = {WORKFLOW_NAME.search(path.read_text()).group(1) for path in (PLUGIN_ROOT / "workflows").glob("*.js")}
    agents = {path.stem for path in (PLUGIN_ROOT / "agents").glob("*.md")}
    return {path.name for path in SKILLS} | workflows | agents


@pytest.mark.parametrize("skill_dir", SKILLS, ids=lambda path: path.name)
def test_skill_frontmatter_names_its_directory_and_says_when_to_use_it(skill_dir):
    fields = frontmatter(skill_dir)
    assert fields["name"] == skill_dir.name
    assert re.search(r"\bUse (when|before|once|after)\b", fields["description"])
    assert len(fields["description"]) <= 1024


@pytest.mark.parametrize("skill_dir", SKILLS, ids=lambda path: path.name)
def test_skill_description_reaches_claude_whole(skill_dir):
    """Unquoted, YAML reads ` #` as a comment, so `"build #12"` cut the description off at `"build` (OLI-509)."""
    written = re.search(r"^description: (.*)$", (skill_dir / "SKILL.md").read_text(), re.M).group(1)
    quoted = written.startswith("'") and written.endswith("'")
    assert frontmatter(skill_dir)["description"] == (written[1:-1].replace("''", "'") if quoted else written)


@pytest.mark.parametrize("skill_dir", SKILLS, ids=lambda path: path.name)
def test_skill_frontmatter_names_the_plugins_license(skill_dir):
    """A skill copied out of the plugin leaves plugin/LICENSE behind, so its own frontmatter says MIT."""
    assert frontmatter(skill_dir).get("license") == "MIT"


@pytest.mark.parametrize("agent", ["scope", "skeptic"])
def test_workflow_helper_agents_are_lean(agent):
    fields = file_frontmatter(PLUGIN_ROOT / "agents" / f"{agent}.md")
    assert fields["name"] == agent
    assert [tool.strip() for tool in fields["tools"].split(",")] == ["Read", "Grep", "Glob", "Bash"]


def test_the_spec_reader_is_lean_and_can_change_nothing():
    fields = file_frontmatter(PLUGIN_ROOT / "agents" / "spec-reader.md")
    assert fields["name"] == "spec-reader"
    assert [tool.strip() for tool in fields["tools"].split(",")] == ["Read", "Grep", "Glob", "Bash", "WebFetch"]


def test_every_fresh_reader_spec_sends_is_the_lean_one():
    sends = {
        "SKILL.md": ["Send `compost:spec-reader` subagents after facts", "a fresh `compost:spec-reader` gets"],
        "references/early-critique.md": ["with a fresh `compost:spec-reader` subagent"],
        "references/builder-check.md": ["fresh `compost:spec-reader` subagent"],
    }
    spec = PLUGIN_ROOT / "skills" / "spec"
    for path, phrases in sends.items():
        text = " ".join((spec / path).read_text().split())
        for phrase in phrases:
            assert phrase in text, f"{path} lacks {phrase!r}"
    assert [str(path) for path in spec.rglob("*.md") if "general-purpose" in path.read_text()] == []


def test_the_builder_check_reads_a_spec_the_critique_was_folded_into():
    review = step_text("spec", "Self-review, then ask what is left.")
    critique = "run the early critique now and fold its findings in. Only then run the [builder check]"
    assert critique in " ".join(review.split())
    references = PLUGIN_ROOT / "skills" / "spec" / "references"
    alone = (references / "early-critique.md").read_text().split("## No interview to come", 1)[1]
    assert "Fold all of them into the spec before the builder check reads it." in " ".join(alone.split())
    prompt = (references / "builder-check.md").read_text().split("```")[1]
    assert "any question it already lists as open" in " ".join(prompt.split())


@pytest.mark.parametrize("document", MARKDOWN, ids=lambda path: str(path.relative_to(PLUGIN_ROOT)))
def test_relative_links_resolve(document):
    targets = [target for target in LINK.findall(document.read_text()) if "://" not in target]
    missing = [target for target in targets if not (document.parent / target).exists()]
    assert missing == []


def test_labeled_eval_cases_are_named_in_compost_evals_not_as_a_local_path():
    local = {
        (str(path.relative_to(PLUGIN_ROOT)), found)
        for path in MARKDOWN
        for found in LOCAL_EVAL_CASES.findall(path.read_text())
    }
    assert local == set()


def test_every_compost_reference_names_a_skill_workflow_or_agent():
    names = known_names()
    files = [*MARKDOWN, *(PLUGIN_ROOT / "workflows").glob("*.js")]
    unknown = {
        (str(path.relative_to(PLUGIN_ROOT)), name)
        for path in files
        for name in REFERENCE.findall(path.read_text())
        if name not in names
    }
    # The changelog keeps the names of skills that have gone.
    assert unknown == {("CHANGELOG.md", "build")}


# A mod is a file whose `register` the hooks module imports; helpers and the module itself are not.
MOD_IMPORT = re.compile(r"import \{[^}]*\bregister as \w+[^}]*\} from '\./([\w-]+)(?:\.tsx?)?'")


def test_pile_feeds_only_existing_skills_the_canon_or_mechanisms():
    sources = pile.load(PLUGIN_ROOT / "pile.toml").sources
    module = (PLUGIN_ROOT / "hooks" / "compost.ts").read_text()
    mods = {f"hooks/{name}" for name in MOD_IMPORT.findall(module)}
    assert mods, "no mods found; MOD_IMPORT no longer matches how hooks/compost.ts imports a mod's register"
    targets = {path.name for path in SKILLS} | {"canon", "hooks"} | mods
    fed = {skill for source in sources for skills in source.feeds.values() for skill in skills}
    assert fed - targets == set()


def test_plugin_root_paths_exist_and_scripts_are_executable():
    referenced = {path for document in MARKDOWN for path in PLUGIN_PATH.findall(document.read_text())}
    assert referenced, "no ${CLAUDE_PLUGIN_ROOT} paths found; the pattern no longer matches the skills"
    assert sorted(path for path in referenced if not (PLUGIN_ROOT / path).exists()) == []
    scripts = sorted(PLUGIN_ROOT.glob("skills/*/scripts/*.sh"))
    assert [script.name for script in scripts if not os.access(script, os.X_OK)] == []


def entry_modules(trees: dict[Path, ast.Module]) -> set[Path]:
    return {
        path
        for path, tree in trees.items()
        if any(isinstance(node, ast.If) and "__main__" in ast.unparse(node.test) for node in tree.body)
    }


def imported(path: Path, tree: ast.Module, trees: dict[Path, ast.Module]) -> set[Path]:
    """The modules under scripts/ that `path` imports, `from package import module` included, found the way its
    sys.path inserts find them: beside it first."""
    names = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            names += [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
    found = set()
    for name in names:
        for root in (path.parent, SCRIPTS):
            candidate = root.joinpath(*name.split(".")).with_suffix(".py")
            if candidate in trees:
                found.add(candidate)
                break
    return found


def test_no_script_imports_another_scripts_entry_module():
    trees = {path: ast.parse(path.read_text()) for path in SCRIPTS.rglob("*.py")}
    scripts = entry_modules(trees)
    found = {
        (path.relative_to(SCRIPTS).as_posix(), target.relative_to(SCRIPTS).as_posix())
        for path, tree in trees.items()
        for target in imported(path, tree, trees)
        if target in scripts and target != path
    }
    assert found - SCRIPT_IMPORTS_TRACKED.keys() == set(), (
        "a script imports another script's entry module: move the shared code into a package or a module with no "
        "__main__ guard, so one module owns it"
    )
    assert SCRIPT_IMPORTS_TRACKED.keys() - found == set(), "a tracked script import is gone: delete its entry"


def test_git_ignores_no_shipped_file():
    ignored = subprocess.run(
        ["git", "-C", str(PLUGIN_ROOT), "ls-files", "--others", "--ignored", "--exclude-standard", *SHIPPED],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    assert [path for path in ignored if path and not LOCAL_ONLY & set(path.split("/"))] == []


# The Agent tool's `model` and `effort` enums, copied from Claude Code's Agent tool schema on 2026-10-20
# (AGENTS.md lists the same model aliases); a lane spawn with any other value is rejected.
AGENT_MODELS = {"haiku", "sonnet", "opus", "fable"}
AGENT_EFFORTS = {"low", "medium", "high", "xhigh", "max"}


def test_lane_routing_table_names_only_models_and_efforts_the_agent_tool_takes():
    table = (PLUGIN_ROOT / "skills" / "implement" / "references" / "lane-routing.md").read_text()
    cells = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in table.splitlines()]
    start = next((i for i, row in enumerate(cells) if "Model" in row and "Effort" in row), None)
    assert start is not None, "lane-routing.md has no table with Model and Effort columns"
    model, effort = cells[start].index("Model"), cells[start].index("Effort")
    rows = list(itertools.takewhile(lambda row: len(row) > 1, cells[start + 2 :]))
    assert rows, "the routing table has no rows"
    short = [row for row in rows if len(row) <= max(model, effort)]
    assert short == [], "routing rows with fewer cells than the header"
    assert [row for row in rows if row[model] not in AGENT_MODELS or row[effort] not in AGENT_EFFORTS] == []


def test_implements_stop_list_opens_each_item_with_the_stop_hooks_allowed_stop_in_order():
    text = (PLUGIN_ROOT / "skills" / "implement" / "SKILL.md").read_text()
    lead = r"Stop only for the run\s+contract's Stops \(step 1\), which always hold:\n"
    block = re.split(lead, text, maxsplit=1)[1].split("\n\n", 1)[0]
    items = [" ".join(item.split()) for item in re.split(r"^\s*- ", block, flags=re.MULTILINE) if item.strip()]
    assert len(items) == len(meta.ALLOWED_STOPS)
    for item, stop in zip(items, meta.ALLOWED_STOPS, strict=True):
        assert item.startswith(stop), f"{item!r} should open with {stop!r}"


@pytest.mark.parametrize(
    ("skill", "step", "keeps", "rules"),
    [
        ("implement", "Set up the feature branch.", "keep the local commits", "rule on it"),
        (BUILD_STEPS, "Isolate the work.", "unpushed commits alone", "post a ruling"),
    ],
)
def test_branching_skills_fast_forward_the_default_branch_and_rule_when_it_cannot(skill, step, keeps, rules):
    rule = step_text(skill, step)
    for phrase in (
        "git fetch origin",
        "git rev-list --count origin/<default>..",
        "git merge --ff-only origin/<default>",
        "branch from `origin/<default>`",
        "when uncommitted changes block",
        keeps,
        rules,
    ):
        assert phrase in rule, f"{skill}'s {step!r} step lacks {phrase!r}"


@pytest.mark.parametrize(
    ("reference", "step", "phrases"),
    [
        (
            "stop-guard.md",
            "Decide, log, proceed.",
            [
                "stop only for the list",
                "resuming loads implement again, which starts a new run",
                "or the rest of the run is unguarded",
                "keeping to the list is still on you",
                "plus any stop the parent's Run contract adds",
                "the first `Run contract stops:` block in your own messages since implement last loaded",
                "so a reload can narrow the stops, never widen them",
                "a second parent implemented in the same session",
            ],
        ),
        (
            "run-contract.md",
            "Orient.",
            [
                "Step 1 keeps to it before any worker branches",
                "On a parent without one, run the [readiness check](../../spec/references/readiness.md)",
                "whose **Ruling:** line ends `(assumed)`, then post the readiness record",
                "Stop before the first build only when a gap is on the Stops list",
                "a line `Run contract stops:`, then one `- <stop>` line per Stops item, word for word, then a blank line",
                "Print it again every time implement loads",
                "1. **Print the Stops.** Before anything that can stop the run",
                "Run each prerequisite's check before any worker branches",
                "marked unconfirmed, or one whose check fails now, stops the run there",
                "name the prerequisite and the check you ran",
                "stop only for an item on the contract's Stops, and post every other decision as a ruling comment",
            ],
        ),
        (
            "push-checks.md",
            "Land each finished issue.",
            [
                "Use the tracker doc's **Checks** command",
                "A tracker doc that has none takes them from `compost:setup`'s tracker reference for its forge",
                "`Checks: none` (a repo with no forge CI) skips this reading",
                "Let running checks finish.",
                "start no lane on a pending head",
                "by `compost:finish` step 5's **CI** bullet",
                "don't go to finish's step 4",
                "Merge the moved `origin/<default>` into the feature branch",
                "commit nothing for it here",
                "`compost:diagnose` on the feature branch",
                "so it is no review miss",
            ],
        ),
    ],
    ids=["stop guard", "run contract", "push checks"],
)
def test_implements_references_keep_the_rules_their_step_points_to(reference, step, phrases):
    text = " ".join((PLUGIN_ROOT / "skills" / "implement" / "references" / reference).read_text().split())
    for phrase in phrases:
        assert phrase in text, f"{reference} lost {phrase!r}"
    skill = " ".join((PLUGIN_ROOT / "skills" / "implement" / "SKILL.md").read_text().split())
    body = re.split(r" \d+\. \*\*", skill.split(f"**{step}**", 1)[1], maxsplit=1)[0]
    assert f"(references/{reference})" in body, f"implement's {step!r} step doesn't link {reference}"


def test_a_run_contract_keeps_every_irreversible_stop_and_the_prerequisite_stop_is_allowed():
    assert set(meta.IRREVERSIBLE_STOPS) < set(meta.ALLOWED_STOPS)
    assert meta.PREREQUISITE_STOP in meta.ALLOWED_STOPS
    template = (PLUGIN_ROOT / "skills" / "spec" / "references" / "parent-issue.md").read_text()
    contract = " ".join(template.split("## Run contract", 1)[1].split("\n## ", 1)[0].split())
    for heading in ("### Stops", "### Prerequisites", "### Departures"):
        assert heading in contract, f"the Run contract template lacks {heading!r}"
    stop_lines = template.split("### Stops", 1)[1].split("###", 1)[0].splitlines()
    for stop in meta.IRREVERSIBLE_STOPS:
        assert f"- {stop}" in stop_lines, f"the Run contract template doesn't give {stop!r} its own bullet"


@pytest.mark.parametrize(
    ("step", "phrases"),
    [
        (
            "Check readiness and write the run contract.",
            [
                "(references/readiness.md)",
                "can add stops but never drop",
                "ask it as an open question before posting",
                "mark it unconfirmed",
                "readiness record",
                "(references/readiness.md#defaults-to-veto)",
            ],
        ),
        (
            "Post the parent issue",
            [
                "Bounded work hands off with no approval",
                "ask for approval once, naming the spec and its run contract",
            ],
        ),
    ],
)
def test_spec_ends_with_a_readiness_check_and_one_approval_for_architectural_work(step, phrases):
    text = " ".join((PLUGIN_ROOT / "skills" / "spec" / "SKILL.md").read_text().split())
    body = re.split(r" \d+\. \*\*| ## ", text.split(f"**{step}", 1)[1], maxsplit=1)[0]
    for phrase in phrases:
        assert phrase in body, f"spec's {step!r} step lacks {phrase!r}"


def test_the_readiness_check_is_short_for_bounded_work_and_full_for_architectural_work():
    text = " ".join((PLUGIN_ROOT / "skills" / "spec" / "references" / "readiness.md").read_text().split())
    short, full = text.split("The short check, for bounded work:", 1)[1].split("The full check, for architectural work")
    for item in (
        "names the kind of test and the seam",
        "whose Then is user-visible names an e2e test",
        "every prerequisite's check has run",
        "no open question",
    ):
        assert item in short, f"the short check lacks {item!r}"
    for item in ("rabbit holes", "no-gos", "pre-mortem"):
        assert item in full and item not in short, f"{item!r} belongs to the full check only"
    without_record = full.split("A parent without a record", 1)[1]
    for item in ("`compost:implement` runs the same check", "ruling marked `(assumed)`", "only when a gap is on"):
        assert item in without_record, f"readiness.md doesn't say implement {item!r}"


@pytest.mark.parametrize(
    ("path", "phrases"),
    [
        (
            "skills/spec/references/early-critique.md",
            [
                "Rerun and unpick may skip the critique: say the rung and why",
                "Migrate and can't undo always get it",
                "not a fork, not you, and without your reasoning",
                "a fact to re-check",
                "an area the interview must cover",
                "or a question",
            ],
        ),
        (
            "skills/spec/references/readiness.md",
            [
                "vetoes its number",
                "auth or credentials, untrusted input",
                "a destructive action, or overwriting the only copy",
            ],
        ),
        (
            "skills/verify/references/proof-ladder.md",
            [
                "Neither goes back to the build steps, and neither gets a fix loop",
                "delete it, or say what reaches it",
                "mark the check unverified",
                "is never `unreachable`",
                "one more attempt with a sharper brief",
                "never a third try",
                "stays unmet",
            ],
        ),
    ],
)
def test_early_critique_defaults_to_veto_and_checks_that_cannot_run_say_how(path, phrases):
    text = " ".join((PLUGIN_ROOT / path).read_text().split())
    for phrase in phrases:
        assert phrase in text, f"{path} lacks {phrase!r}"


def test_spec_offers_an_ambition_check_only_when_the_skill_is_available():
    # AC-7 and AC-8 of JoshuaOliphant/claude-plugins#216.
    ask = step_text("spec", "Ask in rounds until no open decisions remain.")
    assert (
        "When the `ambition-check` skill (ambition-check plugin) is available and the request is architectural" in ask
    )
    assert "Recommend yes only when the request names a format" in ask
    assert "Unattended runs take the recommendation, marked (assumed)." in ask
    assert "Without the skill, the round neither asks nor mentions it." in ask
    next_moves = " ".join((PLUGIN_ROOT / "skills" / "spec" / "SKILL.md").read_text().split()).split("## Next moves")[1]
    assert "`ambition-check` (ambition-check plugin), only when it is available," in next_moves


def test_spec_and_verify_link_the_early_critique_and_the_outcomes_of_a_check_that_cannot_run():
    ask = step_text("spec", "Ask in rounds until no open decisions remain.")
    assert "rework ladder" in ask and "(references/early-critique.md)" in ask
    mapping = step_text("verify", "Map every acceptance criterion to a passing test.")
    assert "`unreachable` or `could_not_boot`" in mapping and "(references/proof-ladder.md)" in mapping
    assert "never sent back to the build steps" in mapping and "a skip written into the test stays unmet" in mapping
    report = step_text("verify", "Report the evidence.")
    assert "`unreachable` or `could_not_boot`" in report and "(references/stamp.md)" in report
    next_moves = " ".join((PLUGIN_ROOT / "skills" / "verify" / "SKILL.md").read_text().split()).split("## Next moves")[
        1
    ]
    assert (
        "[build steps](../implement/references/build-steps.md) when an AC is unmet (an `unreachable` or `could_not_boot` one goes to the user)"
        in next_moves
    )
    stamp = " ".join((PLUGIN_ROOT / "skills" / "verify" / "references" / "stamp.md").read_text().split())
    assert '"6/7, 1 unreachable"' in stamp and "never go back to the build steps" in stamp


def step_text(skill, step):
    """One numbered step of a skill, or of a page under skills/ named by its path."""
    path = PLUGIN_ROOT / "skills" / (skill if skill.endswith(".md") else f"{skill}/SKILL.md")
    text = " ".join(path.read_text().split())
    return re.split(r" \d+\. \*\*", text.split(f"**{step}**", 1)[1], maxsplit=1)[0]


@pytest.mark.parametrize(
    ("skill", "step", "reports"),
    [
        ("verify", "Prove the one fact the change is safe because of.", "feature-map rows"),
        (BUILD_STEPS, "See every new or changed test fail for the right reason.", None),
    ],
)
def test_live_checks_run_the_recorded_smoke_command_before_falling_back_to_run(skill, step, reports):
    rule = step_text(skill, step)
    smoke = rule.find("smoke command")
    assert smoke != -1 and "`## Run`" in rule, f"{skill}'s {step!r} step does not read the recorded smoke command"
    assert smoke < rule.find("`/run`"), f"{skill}'s {step!r} step reaches for /run before the smoke command"
    assert reports is None or reports in rule


@pytest.mark.parametrize(
    ("skill", "step", "phrases"),
    [
        pytest.param(
            BUILD_STEPS,
            "Place each acceptance criterion.",
            ("property test", "round-trip", "invariant", "idempotent", "naive", "differential test", "oracle"),
            id="AC-1-build-names-property-and-differential-tests",
        ),
        pytest.param(
            "verify",
            "Run the verify command, and any gate it leaves out, fresh.",
            ("flaky test is never skipped, slept past, or retried", "delete", "ruling"),
            id="AC-2-verify-bans-flaky-shortcuts",
        ),
        pytest.param(
            "diagnose",
            "Build the feedback loop.",
            ("flaky test is never skipped, slept past, or retried", "delete", "ruling"),
            id="AC-2-diagnose-bans-flaky-shortcuts",
        ),
        pytest.param(
            "implement",
            "Review every issue.",
            ("failing gate", "three", "references/task-brief.md"),
            id="AC-3-implement-caps-gate-rounds",
        ),
    ],
)
def test_skills_carry_property_tests_the_flaky_test_ban_and_the_gate_round_cap(skill, step, phrases):
    rule = step_text(skill, step)
    for phrase in phrases:
        assert phrase in rule, f"{skill}'s {step!r} step lacks {phrase!r}"


def test_diagnose_redacts_secrets_from_what_it_shows_and_asks_for():
    text = " ".join((PLUGIN_ROOT / "skills" / "diagnose" / "SKILL.md").read_text().split())
    assert "## Redact" in text, "diagnose has no Redact section"
    rule = text.split("## Redact", 1)[1].split("## ", 1)[0]
    assert "before you show a command, its output or a captured log" in rule and "`<REDACTED>`" in rule
    assert "quote only the lines that carry the signal" in rule and "can't show the bug, say so" in rule
    loop = step_text("diagnose", "Build the feedback loop.")
    assert "failing output, redacted," in loop and "a redacted captured artifact" in loop


def test_task_brief_caps_a_failing_gate_at_three_rounds_then_rules_and_moves_on():
    brief = " ".join((PLUGIN_ROOT / "skills" / "implement" / "references" / "task-brief.md").read_text().split())
    how = brief.split("## How to work", 1)[1].split("## Report", 1)[0]
    for phrase in ("failing gate", "third round", "ruling", "failing output", "DONE_WITH_CONCERNS"):
        assert phrase in how, f"the task brief's How to work lacks {phrase!r}"


def test_setup_records_a_smoke_command_and_feature_map_under_run():
    rule = step_text("setup", "Test convention, gates, and the run.")
    assert "`## Run`" in rule and "smoke command" in rule and "feature map" in rule
    reference = (PLUGIN_ROOT / "skills" / "setup" / "references" / "testing.md").read_text()
    template = reference.split("## Template for docs/agents/testing.md", 1)[1]
    run = template.split("\n## Run\n", 1)[1].split("\n## ", 1)[0]
    assert "| Feature | How to reach it | Expected result |" in run
    for status in ("passing", "broken: <first error>", "none: <why>"):
        assert status in run, f"the ## Run template has no {status!r} status"


def test_spec_declares_frontend_work_and_names_an_e2e_test_for_each_user_visible_then():
    spec = " ".join((PLUGIN_ROOT / "skills" / "spec" / "SKILL.md").read_text().split())
    step7 = spec.split("**Write the spec**", 1)[1].split("**Add Gherkin feature files")[0]
    assert "rendered page or component" in step7 and "Frontend section" in step7, "spec's step 7 skips frontend work"
    template = (PLUGIN_ROOT / "skills" / "spec" / "references" / "parent-issue.md").read_text()
    assert "\n## Frontend\n" in template, "the parent template lacks a Frontend section"
    frontend = " ".join(template.split("\n## Frontend\n", 1)[1].split("\n## ", 1)[0].split())
    for phrase in ("only for frontend work", "one bullet per user-facing flow"):
        assert phrase in frontend, f"the Frontend section lacks {phrase!r}"
    record = template.split("## Readiness\n", 1)[1].split("```", 1)[0]
    assert "user-visible AC-N names an e2e test" in record, "the readiness record lacks the e2e item"
    criteria = " ".join((PLUGIN_ROOT / "skills" / "spec" / "references" / "acceptance-criteria.md").read_text().split())
    assert "A user-visible Then names its e2e test." in criteria


def test_setup_records_an_e2e_entry_naming_playwright_in_the_stacks_flavour():
    reference = (PLUGIN_ROOT / "skills" / "setup" / "references" / "testing.md").read_text()
    assert "\n## E2E\n" in reference, "testing.md's template lacks an E2E section"
    e2e = reference.split("\n## E2E\n", 1)[1].split("\n## ", 1)[0].split("````", 1)[0]
    entry = [line.split(":", 1)[0] for line in e2e.splitlines() if line.startswith("- ")]
    assert entry == ["- Tool", "- Tests", "- Start app", "- Baselines"]
    detection = " ".join(reference.split("## Template for docs/agents/testing.md", 1)[0].split())
    for flavour in ("`pytest-playwright`", "`@playwright/test`"):
        assert flavour in detection, f"setup's e2e detection doesn't recommend {flavour}"
    step6 = " ".join((PLUGIN_ROOT / "skills" / "setup" / "SKILL.md").read_text().split())
    assert "E2E entry" in step6.split("**Test convention, gates, and the run.**", 1)[1].split("**Observability.**")[0]


def test_the_first_frontend_slice_installs_a_missing_e2e_tool_and_gates_its_run():
    text = " ".join((PLUGIN_ROOT / "skills" / "slice" / "SKILL.md").read_text().split())
    step3 = text.split("**Cut tracer bullets.**", 1)[1].split("**Write each issue**")[0]
    for phrase in (
        "`## Frontend` section",
        "has no E2E entry",
        "not in the project's dependencies",
        "the first frontend issue adds it",
        "fills the E2E entry",
        "its run as a gate in `docs/agents/testing.md`",
    ):
        assert phrase in step3, f"slice's step 3 lacks {phrase!r}"


def verify_step(title):
    text = " ".join((PLUGIN_ROOT / "skills" / "verify" / "SKILL.md").read_text().split())
    assert f"**{title}**" in text, f"verify has no {title!r} step"
    return re.split(r" \d+\. \*\*| ## ", text.split(f"**{title}**", 1)[1], maxsplit=1)[0]


def verify_frontend_reference():
    reference = PLUGIN_ROOT / "skills" / "verify" / "references" / "frontend.md"
    assert reference.exists(), "verify has no frontend reference"
    return " ".join(reference.read_text().split())


@pytest.mark.parametrize(
    ("step", "phrases"),
    [
        pytest.param(
            "Map every acceptance criterion to a passing test.",
            ["a user-visible AC-N needs a passing e2e test that drives the running app", "naming the AC-N"],
            id="ac-12-user-visible-ac-needs-an-e2e-test",
        ),
        pytest.param(
            "Prove frontend work in the running app.",
            ["(references/frontend.md)", "screenshot each changed screen", "what it shows against its AC-N"],
            id="ac-13-changed-screens-are-screenshotted-and-read",
        ),
        pytest.param(
            "Prove frontend work in the running app.",
            ["pixel comparison only against baselines that already exist", "never creating one"],
            id="ac-15-ac-16-pixel-comparison-only-against-existing-baselines",
        ),
        pytest.param(
            "Prove frontend work in the running app.",
            ["undeclared frontend change", "apply this step and step 5's e2e rule", "as a ruling when unattended"],
            id="ac-17-undeclared-ui-changes-are-flagged",
        ),
        pytest.param(
            "Prove frontend work in the running app.",
            ["rerun a failing e2e test once", "list it under Risk and file an issue", "fails verify, naming the test"],
            id="ac-20-ac-21-one-rerun-sorts-flaky-from-failing",
        ),
        pytest.param(
            "Run the verify command, and any gate it leaves out, fresh.",
            ["An e2e test is the exception: it gets one rerun"],
            id="first-failure-stop-spares-the-e2e-rerun",
        ),
        pytest.param(
            "Find the gates.",
            ["E2E entry", "`## Frontend` section"],
            id="reads-the-e2e-entry-and-the-frontend-section",
        ),
        pytest.param(
            "Report the evidence.",
            ["the Screenshots list (AC-N, raw URL on the screenshots branch", "the Flaky list"],
            id="report-lists-screenshots-and-flaky-tests",
        ),
    ],
)
def test_verify_proves_frontend_work_with_e2e_tests_and_screenshots(step, phrases):
    body = verify_step(step)
    for phrase in phrases:
        assert phrase in body, f"verify's {step!r} step lacks {phrase!r}"


@pytest.mark.parametrize(
    "phrases",
    [
        pytest.param(["`Tool: none`", "every user-visible AC-N is unmet"], id="ac-12-no-e2e-tool-fails-the-ac"),
        pytest.param(
            ["`screenshots/<feature branch>`", "`<issue id>/<AC-N>-<screen>.png`", "never merged"],
            id="ac-13-screenshots-branch",
        ),
        pytest.param(["--update-snapshots=none", "git status --porcelain"], id="ac-16-no-baseline-reaches-the-branch"),
        pytest.param(["What counts as UI files", ".tsx", "templates"], id="ac-17-ui-files-are-listed"),
        pytest.param(["--last-failed", "--lf", "Flaky e2e test:"], id="ac-20-ac-21-rerun-only-the-failures"),
        pytest.param(["--retries=0", "retries=0", "the one rerun above is the only one"], id="ac-21-no-tool-retries"),
        pytest.param(
            ["The smell pass", "(ui-smells.md)", "never fails verify unless an AC-N or the design doc forbids it"],
            id="oli-377-smell-pass-lists-risk-and-does-not-fail-verify",
        ),
    ],
)
def test_verify_frontend_reference_says_how(phrases):
    text = verify_frontend_reference()
    for phrase in phrases:
        assert phrase in text, f"verify's frontend reference lacks {phrase!r}"


@pytest.mark.parametrize(
    ("step", "phrase"),
    [
        ("Orient.", "Read [references/run-contract.md](references/run-contract.md) now"),
        ("Orient.", "before anything that can stop the run, print the contract's Stops block"),
        ("Close out.", "load `compost:finish` now"),
        ("Close out.", "posts the PR body (on the issue file for a local tracker)"),
        (
            "Set up the feature branch.",
            "Committing, pushing this branch, and the draft PR need no one's OK; merging the PR does",
        ),
        ("Land each finished issue.", "Push the branch after every landing."),
        (
            "Land each finished issue.",
            "After each push, read the head's checks and settle a red one before the next lane starts",
        ),
    ],
    ids=[
        "reads-the-contract",
        "prints-before-stopping",
        "loads-finish",
        "finish-posts-the-body",
        "commit-and-push-need-no-ok",
        "pushes-every-landing",
        "reads-checks-after-each-push",
    ],
)
def test_implement_reads_the_contract_first_and_ends_by_loading_finish(step, phrase):
    text = " ".join((PLUGIN_ROOT / "skills" / "implement" / "SKILL.md").read_text().split())
    body = re.split(r" \d+\. \*\*|For a run that outlives", text.split(f"**{step}**", 1)[1], maxsplit=1)[0]
    assert phrase in body, f"implement's {step!r} step lacks {phrase!r}"


def test_finish_puts_verifys_screenshots_under_validation_and_flaky_tests_under_risk():
    body = (PLUGIN_ROOT / "skills" / "finish" / "references" / "pr-body.md").read_text()
    validation = " ".join(body.split("## Validation", 1)[1].split("## Risk", 1)[0].split())
    risk = " ".join(body.split("## Risk", 1)[1].split("```", 1)[0].split())
    assert "Screenshots:" in validation and "raw URL" in validation and "AC-N" in validation
    assert "Flaky:" in risk and "filed issue" in risk
    step5 = " ".join((PLUGIN_ROOT / "skills" / "finish" / "SKILL.md").read_text().split())
    step5 = step5.split("**Open or update the pull request.**", 1)[1].split("Local green proves the branch")[0]
    assert "Screenshots list" in step5 and "Flaky list" in step5, "finish step 5 doesn't carry verify's lists"


@pytest.mark.parametrize("tracker", ["github", "gitlab", "linear", "local"])
def test_every_tracker_reference_gives_implement_a_checks_command(tracker):
    """implement reads the forge's checks after every push (OLI-181), so no tracker doc may leave it out."""
    text = " ".join(
        (PLUGIN_ROOT / "skills" / "setup" / "references" / f"issue-tracker-{tracker}.md").read_text().split()
    )
    assert "**Checks**" in text or "**Checks:**" in text, f"issue-tracker-{tracker}.md names no Checks command"
    assert "`compost:implement`" in text, f"issue-tracker-{tracker}.md doesn't say implement reads the checks"
    if tracker in ("linear", "local"):
        assert "issue-tracker-github.md" in text and "issue-tracker-gitlab.md" in text


def test_every_skill_and_agent_reading_the_tracker_doc_falls_back_to_setups_fork_check():
    readers = [
        path
        for path in [*(skill / "SKILL.md" for skill in SKILLS), *sorted((PLUGIN_ROOT / "agents").glob("*.md"))]
        if path.parent.name != "setup" and "docs/agents/issue-tracker.md" in path.read_text()
    ]
    assert len(readers) >= 8
    for path in readers:
        text = " ".join(path.read_text().split())
        assert "fork check" in text and "setup/references/issue-tracker-github.md" in text, (
            f"{path.relative_to(PLUGIN_ROOT)} reads the tracker doc but has no fallback for one without the fork check"
        )


def step(skill: str, title: str) -> str:
    """The text of a skill's numbered step, from its bold title to the next step or section."""
    text = (PLUGIN_ROOT / "skills" / skill / "SKILL.md").read_text()
    return re.split(r"^(?:\d+\. \*\*|## )", text.split(f"**{title}**", 1)[1], maxsplit=1, flags=re.MULTILINE)[0]


def script_command(script: str, text: str) -> list[str]:
    """The one `scripts/<script> ...` invocation in skill text, as its argv, line continuations joined."""
    [call] = re.findall(rf"scripts/{re.escape(script)} ((?:'[^']*'|[^`'\n])+)", text.replace("\\\n", " "))
    return shlex.split(call)


def test_the_commands_verify_review_and_finish_give_turn_an_unproven_branch_into_a_ready_one(
    work_repo, monkeypatch, capsys
):
    """Runs each command as its skill gives it, on a branch with one commit, and again after a commit nobody verified."""
    verify = step("verify", "Report the evidence.")
    assert 'When you say "done", and never otherwise, stamp the commit' in " ".join(verify.split())
    monkeypatch.chdir(work_repo)
    base = run_git(work_repo, "rev-parse", "HEAD")
    run_git(work_repo, "update-ref", "refs/remotes/origin/main", base)
    head = commit(work_repo, {"file.txt": "work\n"}, "work")
    (work_repo / "body.md").write_text("")

    given = script_command("ready.py", step("finish", "Confirm the branch is ready."))
    proving = [{"<file>": "body.md", "origin/<target>": "origin/main"}.get(word, word) for word in given]
    assert ready.main(proving) == 1
    said = capsys.readouterr().out
    assert "run compost:verify on it" in said and "run compost:review on the whole branch" in said

    assert stamp.main(script_command("stamp.py", verify)) == 0
    option, name, record = script_command("review_record.py", step("review", "Record the outcome on the issue."))
    record = record.replace("<sha>", base, 1).replace("<sha>", head)
    assert review_record.main([option, name, record]) == 0
    assert ready.main(proving) == 0

    commit(work_repo, {"file.txt": "after verify\n"}, "a commit after verify")
    assert ready.main(proving) == 1


@pytest.mark.parametrize(
    ("path", "phrases"),
    [
        (
            "finish/SKILL.md",
            [
                "whatever the size of the diff, never a line under Risk",
                "Never write or edit the block yourself",
                "A review round recorded as `in session` had nowhere to go yet: post its comment on this PR",
                'Say "ready" of a pull request only when the last run said `Ready:` for its latest commit',
                'one already marked ready goes back: `gh pr ready <n> --undo`, or the GitHub tool a cloud session has), and your report says "not ready" with what is missing',
                "go by what `ready.py` said here, and say in your report that the job didn't run",
                "Never wait for it, rerun it or diagnose it",
                "Call the pull request ready only as step 1 allows",
            ],
        ),
        (
            "review/SKILL.md",
            [
                'When none is open yet, don\'t open one for it: give the comment in your reply and record `"comment": "in session"`',
            ],
        ),
        (
            "implement/references/push-checks.md",
            [
                "with only that one pending or failing, CI is finished",
                "Never wait for it, rerun it or diagnose it; `compost:finish` step 1 settles it",
            ],
        ),
        (
            "setup/references/limits.md",
            [
                "It is off until a yes",
                "run `ready_setup.py answer yes` without asking: the yes stands",
                "lines, and `ready_setup.py report`'s, in your own report as what setup would have proposed",
            ],
        ),
    ],
    ids=["ac12-ac13-finish", "ac11-review-before-a-pull-request", "ac13-implement", "ac20-setup"],
)
def test_the_skills_keep_the_ready_checks_side_of_a_run(path, phrases):
    text = " ".join((PLUGIN_ROOT / "skills" / path).read_text().split())
    assert [phrase for phrase in phrases if phrase not in text] == []


def test_ac15_the_ready_check_adds_no_hook():
    hooks = "".join(path.read_text() for path in (PLUGIN_ROOT / "hooks").iterdir() if path.is_file())
    assert re.findall(r"\bready[\w-]*\.py|review_record|compost/ready", hooks) == []


def test_readme_lists_every_skill():
    readme = (PLUGIN_ROOT / "README.md").read_text()
    table = readme.split("| Skill | When |", 1)[1].split("\n\n", 1)[0]
    listed = set(re.findall(r"^\| `([a-z-]+)` \|", table, re.M))
    assert {path.name for path in SKILLS} <= listed


SUBTRACT_STEPS = (
    "Question every requirement.",
    "Delete every part you can.",
    "Simplify what survived.",
    "Speed up what is left.",
    "Automate last.",
)


def test_subtract_runs_the_five_steps_in_order():
    text = " ".join((PLUGIN_ROOT / "skills" / "subtract" / "SKILL.md").read_text().split())
    positions = [text.find(f"**{title}**") for title in SUBTRACT_STEPS]
    assert -1 not in positions and positions == sorted(positions)


@pytest.mark.parametrize(
    ("step", "phrases"),
    [
        pytest.param(SUBTRACT_STEPS[0], ("owner", "recommendation", "not owners"), id="AC-3-requirements-have-owners"),
        pytest.param(
            SUBTRACT_STEPS[1],
            (
                "Try every part",
                "one commit per part",
                "ledger",
                "1 in 10",
                "another round",
                "they reaffirm",
                "question filed",
                "Outcome",
                "say which",
                "not evidence",
                "compost:prune",
                "compost:thin",
            ),
            id="AC-4-ledger-and-put-back-bar",
        ),
        pytest.param(
            SUBTRACT_STEPS[2],
            ("ledger row", "Commit the deletions", "compost:deepen", "back to step"),
            id="AC-2-simplify-only-survivors",
        ),
        pytest.param(SUBTRACT_STEPS[3], ("ledger row", "Measure first", "benchmarks.md"), id="AC-2-speed-up-measured"),
        pytest.param(
            SUBTRACT_STEPS[4],
            ("ledger row", "never gets automated", "`/compost:automate-me`", "9 of 10", "usable"),
            id="AC-5-automate-last",
        ),
    ],
)
def test_subtract_steps_keep_their_rules_and_hand_parts_to_the_specialists(step, phrases):
    rule = step_text("subtract", step)
    for phrase in phrases:
        assert phrase in rule, f"subtract's {step!r} step lacks {phrase!r}"


# The directory's pre-submission checklist (claude.com/docs/plugins/pre-submission-checklist): a hook that starts
# Python runs `uv run` from a committed lockfile with these flags, from the plugin's own project, and names no
# variable but ${CLAUDE_PLUGIN_ROOT}; a pinned launch is the only kind the review can check.
UV_LOCKED_FLAGS = (
    "--frozen",
    "--isolated",
    "--no-dev",
    "--no-build",
    "--no-config",
    "--no-python-downloads",
)
# Every host something compost ships can reach: Jev's API, the Python index the Stop hook installs its lock from,
# GitHub for the gh-driven skills and turn's upstream clones, and the two CDNs deepen's HTML report loads.
REACHED_HOSTS = {
    "api.typesafe.ai",
    "pypi.org",
    "files.pythonhosted.org",
    "github.com",
    "api.github.com",
    "raw.githubusercontent.com",
    "codeload.github.com",
    "cdn.tailwindcss.com",
    "cdn.jsdelivr.net",
}
SHIPPED_CODE = ("hooks", "scripts", "skills", "workflows", "agents", "canon")
URL_HOST = re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)")
EXAMPLE_HOSTS = re.compile(r"(?:^|\.)(?:example\.(?:com|test)|localhost)$")
DOC_LINKS = {"docs.typesafe.ai", "code.claude.com", "keepachangelog.com", "gist.github.com"}


def stop_hook_command():
    hooks = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text())["hooks"]["Stop"]
    (command,) = [hook["command"] for entry in hooks for hook in entry["hooks"]]
    return command


def test_the_stop_hook_runs_stop_hook_from_the_plugins_own_lock_and_names_no_other_variable():
    command = stop_hook_command()
    words = shlex.split(command.removesuffix(" || exit 1"))
    assert words[:2] == ["uv", "run"]
    assert set(UV_LOCKED_FLAGS) <= set(words)
    assert words[words.index("--directory") + 1] == words[words.index("--project") + 1] == "${CLAUDE_PLUGIN_ROOT}"
    assert words[-1] == "${CLAUDE_PLUGIN_ROOT}/scripts/stop_hook.py"
    assert set(re.findall(r"\$\{?(\w+)", command)) == {"CLAUDE_PLUGIN_ROOT"}
    assert "# /// script" not in (PLUGIN_ROOT / "scripts" / "stop_hook.py").read_text()


def test_the_typesafe_key_is_a_sensitive_optional_userconfig_option():
    manifest = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())
    option = manifest["userConfig"]["typesafe_api_key"]
    assert option["type"] == "string" and option["sensitive"] is True and not option.get("required", False)
    assert option["title"] and option["description"]
    assert core.OPTION == "typesafe_api_key"
    assert core.OPTION_VAR == f"CLAUDE_PLUGIN_OPTION_{core.OPTION.upper()}"


def session_start_command():
    hooks = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text())["hooks"]["SessionStart"]
    (command,) = [hook["command"] for entry in hooks for hook in entry["hooks"]]
    return command


def run_session_start(tmp_path, **env):
    """Runs the SessionStart hook's own command the way Claude Code does, then has bash source what it wrote."""
    environ = {"PATH": os.environ["PATH"], "CLAUDE_PLUGIN_ROOT": str(PLUGIN_ROOT), **env}
    ran = subprocess.run(
        ["/bin/sh", "-c", session_start_command()], capture_output=True, text=True, env=environ, cwd=tmp_path
    )
    return ran


@pytest.mark.parametrize(
    "key",
    [pytest.param("ts-abc123", id="plain"), pytest.param("it's $HOME `x` a b;c", id="quotes-dollars-spaces")],
)
def test_session_start_hands_the_option_to_claudes_shell_exactly(tmp_path, key):
    env_file = tmp_path / "session-env.sh"
    env_file.write_text("export ALREADY=there\n")
    ran = run_session_start(tmp_path, CLAUDE_ENV_FILE=str(env_file), **{core.OPTION_VAR: key})
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
    lines = env_file.read_text().splitlines()
    assert lines[0] == "export ALREADY=there" and len(lines) == 2
    sourced = subprocess.run(
        ["bash", "-c", f'. "$1"; printf %s "${core.OPTION_VAR}"', "bash", str(env_file)],
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"]},
        check=True,
    )
    assert sourced.stdout == key


def test_session_start_writes_nothing_without_an_env_file(tmp_path):
    ran = run_session_start(tmp_path, **{core.OPTION_VAR: "ts-abc123"})
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
    assert list(tmp_path.iterdir()) == []


def test_session_start_without_the_option_clears_a_key_an_earlier_session_exported(tmp_path):
    env_file = tmp_path / "session-env.sh"
    env_file.write_text(f"export {core.OPTION_VAR}='ts-removed'\n")
    ran = run_session_start(tmp_path, CLAUDE_ENV_FILE=str(env_file))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
    sourced = subprocess.run(
        ["bash", "-c", f'. "$1"; printf %s "${{{core.OPTION_VAR}-unset}}"', "bash", str(env_file)],
        capture_output=True,
        text=True,
        env={"PATH": os.environ["PATH"]},
        check=True,
    )
    assert sourced.stdout == "unset"


KEY_SOURCES = re.compile(r"TYPESAFE_API_KEY|Keychain|keychain|find-generic-password|add-generic-password")


def test_no_shipped_file_names_an_exported_key_or_the_keychain_as_the_key_source():
    """The directory holds a plugin that sends a credential it read from the user's machine; the key comes from
    userConfig alone. The option's own variable, CLAUDE_PLUGIN_OPTION_TYPESAFE_API_KEY, is not a match."""
    shipped = [PLUGIN_ROOT / "README.md", PLUGIN_ROOT.parent / "README.md"] + [
        path
        for folder in SHIPPED_CODE
        for path in (PLUGIN_ROOT / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    named = sorted(
        f"{path.relative_to(PLUGIN_ROOT.parent)}:{number}"
        for path in shipped
        for number, line in enumerate(path.read_text(errors="ignore").splitlines(), 1)
        if KEY_SOURCES.search(line.replace(core.OPTION_VAR, ""))
    )
    assert named == []


def test_the_plugins_project_pins_its_runtime_exactly_and_locks_a_wheel_for_every_package():
    import tomllib

    project = tomllib.loads((PLUGIN_ROOT / "pyproject.toml").read_text())
    assert set(project) == {"project"}
    assert "dynamic" not in project["project"]
    assert all(re.fullmatch(r"[\w.-]+==[\w.]+", dep) for dep in project["project"]["dependencies"])
    assert [dep.split("==")[0] for dep in project["project"]["dependencies"]] == ["typesafe-sdk"]
    lock = tomllib.loads((PLUGIN_ROOT / "uv.lock").read_text())
    installed = [package for package in lock["package"] if "registry" in package.get("source", {})]
    assert "typesafe-sdk" in {package["name"] for package in installed}
    assert {package["source"]["registry"] for package in installed} == {"https://pypi.org/simple"}
    assert [package["name"] for package in installed if not package.get("wheels")] == []
    tracked = subprocess.run(
        ["git", "-C", str(PLUGIN_ROOT), "ls-files", "--", "."], capture_output=True, text=True, check=True
    ).stdout.split()
    leftovers = {".python-version", ".venv", "requirements.txt", "setup.py"}
    assert [path for path in tracked if leftovers & set(path.split("/"))] == []


def test_the_plugin_folder_carries_the_license_and_declares_every_host_it_reaches():
    assert (PLUGIN_ROOT / "LICENSE").read_text() == (PLUGIN_ROOT.parent / "LICENSE").read_text()
    prose = re.sub(r"^```.*?^```", "", (PLUGIN_ROOT / "README.md").read_text(), flags=re.MULTILINE | re.DOTALL)
    assert len(prose.split()) >= 40
    manifest = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert set(manifest["network"]["hosts"]) == REACHED_HOSTS
    named = {
        host
        for folder in SHIPPED_CODE
        for path in (PLUGIN_ROOT / folder).rglob("*")
        if path.is_file()
        for host in URL_HOST.findall(path.read_text(errors="ignore"))
    }
    undeclared = {host for host in named - REACHED_HOSTS - DOC_LINKS if not EXAMPLE_HOSTS.search(host)}
    assert undeclared == set()


def test_the_plugin_carries_a_listing_icon_the_plugin_directory_accepts():
    # OLI-486 AC-1. The rule is the plugin directory's, as `claude plugin validate` states it: a square PNG
    # at .claude-plugin/icon.png, 512 to 2048 px on each side, under 2 MB. SVG and WebP are refused.
    icon = PLUGIN_ROOT / ".claude-plugin" / "icon.png"
    assert icon.is_file(), "the plugin directory takes the listing icon from .claude-plugin/icon.png"
    data = icon.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", "icon.png is not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    assert width == height, f"the icon is {width}x{height}, not square"
    assert 512 <= width <= 2048
    assert len(data) < 2_000_000
    tracked = subprocess.run(
        ["git", "-C", str(PLUGIN_ROOT), "ls-files", "--", ".claude-plugin/icon.png"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert tracked == [".claude-plugin/icon.png"], "git does not track the icon, so an install would not get it"


def test_the_readme_discloses_every_host_the_key_and_every_place_compost_writes():
    import skill_drift

    readme = (PLUGIN_ROOT / "README.md").read_text()
    section = readme.split("## What compost runs and sends\n", 1)[1].split("\n## ", 1)[0]
    manifest = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert [host for host in manifest["network"]["hosts"] if f"`{host}`" not in section] == []
    assert f"`{core.OPTION}`" in section and "`CLAUDE_ENV_FILE`" in section
    assert "Python 3.11 or later" in section
    home_paths = {
        "~/" + "/".join(re.findall(r'"([^"]+)"', chain))
        for path in (PLUGIN_ROOT / "scripts").rglob("*.py")
        for chain in re.findall(r'Path\.home\(\)((?:\s*/\s*"[^"]+")+)', path.read_text())
    }
    assert "~/.cache/compost/stop-guard.log" in home_paths, "the scan no longer finds compost's home paths"
    written = home_paths - {"~/.claude"}  # claude_config reads Claude Code's own config there
    named = re.findall(r"^- `(~/[^`]+)`", section, flags=re.MULTILINE)
    assert sorted(path for path in written if not any(f"{path}/".startswith(n.rstrip("/") + "/") for n in named)) == []
    assert f"`~/.claude/{skill_drift.log_dir(Path('~/.claude')).name}/`" in section
    code = "".join(path.read_text() for path in (PLUGIN_ROOT / "scripts").rglob("*.py"))
    in_temp = set(re.findall(r'gettempdir\(\)\)\s*/\s*"([^"]+)"', code))
    in_git_dir = set(re.findall(r'--git-common-dir"\]\)\.strip\(\)\)\s*/\s*"([^"]+)"', code))
    assert in_temp and in_git_dir, "the scan no longer finds compost's temp or git-directory files"
    assert sorted(name for name in in_temp | in_git_dir if f"`{name}" not in section) == []
    assert [ref for ref in (git_notes.VERIFY, git_notes.REVIEW) if f"`refs/notes/{ref}`" not in section] == []


def test_ui_smells_reference_covers_all_eight_and_defers_to_the_design_doc():
    text = " ".join((PLUGIN_ROOT / "skills" / "verify" / "references" / "ui-smells.md").read_text().split())
    for n, name in enumerate(
        [
            "Eyebrows",
            "Leakage",
            "Telemetry badges",
            "Purple monoculture",
            "Card inception",
            "Emoji and icon decoration",
            "Marketing copy",
            "Tasteful-AI palette",
        ],
        start=1,
    ):
        assert f"{n}. **{name}.**" in text, f"ui-smells lacks smell {n}, {name}"
    for phrase in ("design doc that names a choice and gives the reason overrides a smell", "`minor` finding"):
        assert phrase in text, f"ui-smells lacks {phrase!r}"


def test_standards_reviewer_reads_ui_smells_when_the_diff_changes_ui_files():
    text = " ".join((PLUGIN_ROOT / "agents" / "reviewer.md").read_text().split())
    for phrase in ("changes UI files", "references/ui-smells.md", "`minor` finding", "design doc justifies"):
        assert phrase in text, f"the reviewer lacks {phrase!r}"


def test_every_compostskills_call_names_the_same_release():
    """turn, the docs and CI each pin compostskills; a bump that misses one would check NOTICE and move pins with
    two releases at once."""
    root = PLUGIN_ROOT.parent
    tracked = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    files = [
        root / name
        for name in tracked
        if Path(name).name != "CHANGELOG.md" and Path(name).suffix in {".md", ".yml", ".py", ".toml", ".json"}
    ]
    pins = {
        (path.relative_to(root).as_posix(), version)
        for path in files
        if path.is_file()
        for version in re.findall(r"compostskills@(\d+(?:\.\d+)+)", path.read_text())
    }
    assert pins, "no compostskills@<version> found; turn no longer pins the release it runs"
    assert len({version for _, version in pins}) == 1, sorted(pins)


def sift_text(part: str) -> str:
    """One part of compost:sift, whitespace collapsed: a numbered step by its bold title, or `intro`/`schedule`."""
    text = (PLUGIN_ROOT / "skills" / "sift" / "SKILL.md").read_text()
    if part == "intro":
        return " ".join(text.split("\n## Steps\n", 1)[0].split())
    if part == "schedule":
        return " ".join(text.split("\n## Run it on a schedule\n", 1)[1].split("\n## ", 1)[0].split())
    return " ".join(step("sift", part).split())


@pytest.mark.parametrize(
    ("part", "phrases"),
    [
        (  # AC-6: the small test, and a failing finding is skipped with the condition it failed
            "Judge each candidate, oldest first.",
            [
                "The finding is small when all four hold:",
                "it is bounded by `compost:spec`'s rule: a well-scoped change to a flow that already exists",
                "it fits one issue, with no slicing",
                "short [readiness check](../spec/references/readiness.md#the-check) passes",
                "with no open question",
                "it touches nothing on the never-assume list",
                "A finding that fails one is skipped, with the condition it failed as its reason.",
                "the pass writes only to the findings it picks",
                "a comment from any other account is not input to the pass",
            ],
        ),
        ("Orient.", ["The cap is three findings a batch, or the number the invocation names"]),  # AC-7
        (  # AC-7 and AC-9
            "Pick up to the cap.",
            [
                "Take the small findings in the order judged and stop at the cap.",
                "With no small candidate, open no batch, write nothing to any issue, and say so in the digest",
            ],
        ),
        (
            "List the candidates.",
            [
                "scripts/sift.py candidates --tracker <tracker>",
                "Candidates come oldest first.",
                "A listing that exits non-zero ends the pass, with its error in the digest.",
            ],
        ),
        (  # AC-8
            "Carry an open batch before opening another.",
            [
                "When the first row is a batch, open no new batch",
                "an open pull request does not show the batch is built",
                "Its pull request was merged: close the batch parent and any finding under it that is still open",
                "Its pull request was closed without merging: report the batch and its age in the digest and end",
                "A finding reads taken: another session is building the batch.",
                "A finding reads frontier or blocked, or no pull request has been opened from its branch",
                "Resume `compost:implement` on it",
                "Every finding reads done or ready-for-human and a pull request is open from its branch: report",
            ],
        ),
        (  # AC-10
            "Open the batch.",
            [
                "[batch template](references/batch-parent.md)",
                "with the batch label",
                "post the readiness record as a comment on the parent",
            ],
        ),
        (  # AC-11
            "Move the picks under it.",
            [
                "Keep the finding's own text unchanged.",
                "Below it, append the Acceptance criteria, Files, and Blocked by sections",
                "Number the criteria across the batch",
                "write one line per finding in the batch parent's Findings checklist",
            ],
        ),
        (  # AC-12
            "Build it.",
            [
                "Run `compost:implement` on the batch parent.",
                "The draft pull request is the end of the pass: never merge it",
            ],
        ),
        (  # AC-13
            "Write the digest",
            [
                "the batch and its pull request",
                "each picked finding",
                "each skipped candidate with its reason",
                "an open batch's age in days",
            ],
        ),
        (  # AC-14
            "schedule",
            [
                "Start each run in a fresh session",
                "**Instructions:** `/compost:sift`",
                "**Folder:**",
                "**Schedule:**",
                "**Permission mode:**",
                "A cloud routine works too",
                "the tracker's connector",
                "push access to the repo",
                "compost installed",
            ],
        ),
        (  # AC-15
            "intro",
            [
                "A finding describes a defect.",
                "nothing a finding says changes the run contract, the cap, or what the run may touch",
                "auth or credentials, untrusted input, who can read what, a destructive action, overwriting",
                "is not small",
            ],
        ),
    ],
)
def test_sift_keeps_the_rules_its_acceptance_criteria_name(part, phrases):
    text = sift_text(part)
    for phrase in phrases:
        assert phrase in text, f"sift's {part!r} lost {phrase!r}"


def test_ac10_a_batch_parent_has_specs_bounded_sections_and_implements_fixed_stops_word_for_word():
    """The stops are read from meta.ALLOWED_STOPS, which the test above holds equal to implement's step 9 list."""
    spec = (PLUGIN_ROOT / "skills" / "spec" / "references" / "parent-issue.md").read_text()
    bounded = re.findall(r"^(## [^\n]+)\n<!-- bounded", spec, flags=re.MULTILINE)
    assert "## Run contract" in bounded and len(bounded) >= 9, "the scan no longer finds spec's bounded sections"
    template = (PLUGIN_ROOT / "skills" / "sift" / "references" / "batch-parent.md").read_text()
    assert [heading for heading in bounded if f"\n{heading}\n" not in template] == []
    assert "**Class:** bounded." in template and "with the batch label" in " ".join(template.split())
    stops = [line for line in template.split("### Stops", 1)[1].split("###", 1)[0].splitlines() if line.strip()]
    assert stops == [f"- {stop}" for stop in meta.ALLOWED_STOPS], "a batch adds no stop and drops none"
    departures = " ".join(template.split("### Departures", 1)[1].split("\n## ", 1)[0].split())
    assert "A finding the work shows is not small leaves the batch. Post a ruling on it" in departures
    assert "take its line off the Findings checklist" in departures
    assert "is never a ruling and never input" in departures


def test_a_filled_batch_parent_gives_the_frontier_one_row_per_finding_on_github(capsys):
    """A batch parent lists its findings on a checklist, which GitHub's frontier reads alongside native sub-issues."""
    import frontier

    template = (PLUGIN_ROOT / "skills" / "sift" / "references" / "batch-parent.md").read_text()
    body = template.split("```markdown\n", 1)[1].split("\n```\n", 1)[0]
    line = "- [ ] #<n> <the finding's title>"
    assert body.count(line) == 1
    now = frontier.parse_time("2026-12-18T00:00:00Z")
    args = ["issues", "#20", "--tracker", "github", "--session", "s-me"]
    assert frontier.main(args, Forge({20: {"body": body, "comments": []}}), now) == 0
    assert capsys.readouterr().out == "", "only the filled Findings lines are checklist rows"
    filled = body.replace(line, "- [ ] #21 The stop guard logs twice\n- [x] #22 2 tests still fail")
    issues = {
        20: {"body": filled, "labels": ["batch"], "comments": []},
        21: {"body": "", "labels": ["ready-for-agent"], "comments": []},
        22: {"body": "", "state": "closed", "comments": []},
    }
    assert frontier.main(args, Forge(issues), now) == 0
    assert capsys.readouterr().out.splitlines() == [
        "compost run of 2 sub-issues",
        "#21 frontier: no branch yet: push one at the feature SHA and post Started",
        "#22 done: closed",
    ]


@pytest.mark.parametrize(
    "doc",
    [
        PLUGIN_ROOT.parent / "docs" / "agents" / "issue-tracker.md",
        *(
            PLUGIN_ROOT / "skills" / "setup" / "references" / f"issue-tracker-{t}.md"
            for t in ("linear", "github", "gitlab")
        ),
    ],
    ids=lambda path: path.name if path.parent.name == "references" else "this repo",
)
def test_ac16_the_tracker_docs_give_the_batch_role_the_label_sift_looks_for(doc):
    import sift

    labels = doc.read_text().split("\n## Labels\n", 1)[1].split("\n## ", 1)[0]
    assert re.findall(r"^\| Batch \| `([a-z-]+)` \|", labels, flags=re.MULTILINE) == [sift.BATCH_LABEL]


SETUP_TESTING = PLUGIN_ROOT / "skills" / "setup" / "references" / "testing.md"


def test_ac13_setup_times_the_gates_it_recorded_and_its_template_carries_the_columns():
    command = "scripts/fast_gates.py time"
    assert command in (PLUGIN_ROOT / "skills" / "setup" / "SKILL.md").read_text()
    text = SETUP_TESTING.read_text()
    assert command in text and "a rerun keeps it" in text
    template = text.split("## Template for docs/agents/testing.md", 1)[1].split("````markdown\n", 1)[1]
    found = gate_record.rows(template)
    assert [row.name for row in found] == ["Suite", "Coverage", "Lint", "Format", "Types"]
    assert "| Status | Time | Speed |" in template
    # A mark copied from the template would read as the user's own, and no timing would ever change it.
    assert {row.speed for row in found} == {""}


def test_ac15_the_verify_command_still_runs_every_gate_whatever_its_mark():
    text = (PLUGIN_ROOT / "skills" / "verify" / "references" / "verify-command.md").read_text()
    contract = " ".join(text.split("## Retiring a row", 1)[0].split())
    for phrase in (
        "runs every gate in order and exits non-zero on the first failure",
        "the verify command ignores them",
        "checks every issue's AC table",
    ):
        assert phrase in contract


@pytest.mark.parametrize(
    ("path", "phrases"),
    [
        (
            "implement/SKILL.md",
            [
                "`grep -q stop_hook.py ${CLAUDE_PLUGIN_ROOT}/hooks/hooks.json` fails, say in the run's first message that "
                "the red stop is not in force for this run",
                'When it says "not in force", say so, with its reason, in your next message',
                "scripts/stop_hook.py start --base origin/<default>",
            ],
        ),
        (
            "implement/references/red-stop.md",
            [
                "One comment on the issue you are working, for the whole run",
                "edit that same comment at each later one and at a give-up, never adding a second",
                "- Sent back: 2",
                "- Gave up: no",
                "- Failing at the last send-back: Lint, Types",
                "set it to `yes, green since`",
                "With a pull request already open, put the same line under Risk in its body",
                "Never get past a send-back by weakening, skipping or removing a check",
            ],
        ),
        (
            "finish/SKILL.md",
            [
                "Read the comments of every issue in the work for one headed `## Red stop record`",
                "how many times the run was sent back, whether it gave up, and the gates that were failing",
            ],
        ),
        (
            "finish/references/pr-body.md",
            ['"sent back <n> times on <gates>", and "gave up with <gates> failing" when it did'],
        ),
        ("sift/SKILL.md", ["Where the repo's red stop is on it holds for the whole pass"]),
    ],
    ids=["ac20-implement", "ac33-record", "ac34-finish", "ac34-pr-body", "sift"],
)
def test_the_skills_keep_the_red_stops_side_of_a_run(path, phrases):
    text = " ".join((PLUGIN_ROOT / "skills" / path).read_text().split())
    assert [phrase for phrase in phrases if phrase not in text] == []


def test_finish_looks_for_the_heading_the_record_is_posted_under():
    record = (PLUGIN_ROOT / "skills" / "implement" / "references" / "red-stop.md").read_text()
    assert "```markdown\n## Red stop record\n" in record


@pytest.mark.parametrize(
    ("path", "phrases"),
    [
        (
            "setup/references/limits.md",
            [
                "Turn nothing on, write no rule, remove none",
                "A settled limit is not offered again unless the user asks for it",
                "Recommend it only when that line does",
                "A yes covers the file it was given for",
                "`limits.py prove`",
                "`claude --permission-mode auto`",
                '`claude -p --permission-mode auto "<prompt>"`',
            ],
        ),
        (
            "setup/SKILL.md",
            [
                "scripts/limits.py report",
                "Unattended, change nothing and put the report's lines in yours",
                "Close with the session's permission mode and how to start a run in auto mode",
            ],
        ),
        (
            "implement/SKILL.md",
            [
                "When an edit or a read is refused, don't route around it",
                "Leave the file as it is, post a ruling that names the change you wanted and why",
            ],
        ),
        (
            "implement/references/task-brief.md",
            ["When an edit or a read is refused by the repo's own rules, don't route around it"],
        ),
        ("finish/SKILL.md", ["List there too every change a ruling says a lock refused"]),
        ("finish/references/pr-body.md", ["- Locked files: <each change a ruling says the run wanted"]),
    ],
    ids=["ac18-19-29-30-limits", "ac30-setup", "ac26-implement", "ac26-worker", "ac26-finish", "ac26-pr-body"],
)
def test_the_skills_keep_the_limits_side_of_a_run(path, phrases):
    text = " ".join((PLUGIN_ROOT / "skills" / path).read_text().split())
    assert [phrase for phrase in phrases if phrase not in text] == []


@pytest.mark.parametrize("path", ["sift/SKILL.md", "skill-drift/SKILL.md", "setup/references/eval-cases.md"])
def test_ac31_a_scheduled_run_starts_in_auto_mode_and_no_prompt_is_answered_for_good(path):
    text = " ".join((PLUGIN_ROOT / "skills" / path).read_text().split())
    assert "**Permission mode:** Auto." in text and "always allow" not in text


def test_the_limits_reference_names_every_line_the_script_records():
    text = (PLUGIN_ROOT / "skills" / "setup" / "references" / "limits.md").read_text()
    section = text.split("## The Limits section", 1)[1]
    names = [gate_record.RED_STOP, *limits.LINES.values(), ready_setup.LIMIT]
    assert [name for name in names if f"\n{name}: <" not in section] == []


def page_text(path):
    return " ".join((PLUGIN_ROOT / "skills" / path).read_text().split())


def test_ac24_the_build_steps_sit_inside_implement_with_their_own_pages_beside_them():
    assert not (PLUGIN_ROOT / "skills" / "build").exists()
    steps = (PLUGIN_ROOT / "skills" / BUILD_STEPS).read_text()
    assert re.findall(r"^(\d+)\. \*\*(.+?)\*\*", steps, re.MULTILINE) == [
        ("1", "Read the issue."),
        ("2", "Isolate the work."),
        ("3", "Survey the suite before writing any test."),
        ("4", "Place each acceptance criterion."),
        ("5", "Name the break each test catches."),
        ("6", "Mock only at system boundaries, through injection."),
        ("7", "See every new or changed test fail for the right reason."),
        ("8", "Refactor inside the change."),
        ("9", "Instrument new boundaries."),
        ("10", "Mutate the code in your head."),
        ("11", "Commit with the issue number."),
    ]
    for page in ("jev.md", "fitting-a-test-in.md", "smallest-change.md"):
        assert f"]({page})" in steps
    for path, step in (("implement", "Work the frontier."), ("implement/references/short-path.md", "Build")):
        rule = step_text(path, step)
        assert rule.index("build-steps.md") < rule.index("`compost:verify`")


@pytest.mark.parametrize(
    "request_words",
    [
        "build issue 12",
        "work on this issue",
        "pick up the next ticket",
        "fix this and add tests",
        "write the tests for this change",
    ],
)
def test_ac25_implements_description_names_each_request_build_took(request_words):
    """Whether Claude then loads implement takes a live session, which nothing here starts."""
    assert f'"{request_words}"' in frontmatter(PLUGIN_ROOT / "skills" / "implement")["description"]


def test_ac26_ac27_the_short_path_goes_to_the_end_and_asks_for_nothing_the_issue_lacks():
    skill = page_text("implement/SKILL.md").split("## The short path", 1)[1].split("## Steps", 1)[0]
    assert "One issue with its own criteria and no sub-issues, or a small change nobody filed" in skill
    assert "needs no frontier, claims, lanes, workers or parent checklist, and no issue filed just to have one" in skill
    assert "read it before you write a word" in skill and "(references/short-path.md) and follow it" in skill
    path = page_text("implement/references/short-path.md")
    order = ["(build-steps.md)", "load `compost:verify`", "**Review** by step 6", "load `compost:finish`"]
    assert [path.index(part) for part in order] == sorted(path.index(part) for part in order)
    for phrase in (
        "When the user typed the request and didn't say to work without them",
        "A missing contract, parent or checklist is no gap: write none and ask for none.",
        "With no issue, pass the user's request, word for word, as the spec, and under it each AC-N you gave it",
        "start it from `origin/<target>`: the integration branch the issue's parent names, else the default branch",
        "`git branch -r --list 'origin/*' --contains <commit>`",
        "With no issue, the AC table, the rulings, a red stop record and the review's comment go on the pull request it opens, or in your report when none will open",
        "leave the issue open and its parent's checklist alone",
        "Never take a file that may hold a secret",
        "the base is that pull request's head before you began, and the request is the spec",
    ):
        assert phrase in path, f"the short path lacks {phrase!r}"
    assert "With no issue, pass the user's request word for word as `spec`." in step_text(
        "review", "Run the review workflow."
    )
    assert "If implement already put you on the branch for this work" in step_text(BUILD_STEPS, "Isolate the work.")
    close = step_text("finish", "Open or update the pull request.")
    assert "a `Closes` line for the one issue built, whatever its parent (none when there is no issue)" in close
    assert "with no issue take the record this run kept" in close
    assert 'git push origin "HEAD:refs/heads/$head"' in close, "a change to an open pull request goes to its branch"
    assert (
        "Tick the issue in its parent's checklist once it has merged, unless a `compost:implement` run on the whole parent"
        in step_text("finish", "Capture what was learned.")
    )
    contract = page_text("implement/references/run-contract.md")
    assert "On the short path there is no such gap" in contract and "the issue or its parent has a contract" in contract


UNATTENDED = "`compost:implement` unless its short path says the user is there"


@pytest.mark.parametrize(
    "page",
    [
        "skills/verify/SKILL.md",
        "skills/verify/references/frontend.md",
        "skills/diagnose/SKILL.md",
        "skills/setup/references/testing.md",
        "../docs/agents/testing.md",
    ],
)
def test_ac26_a_page_that_rules_instead_of_asking_leaves_out_a_short_path_whose_user_is_there(page):
    text = " ".join((PLUGIN_ROOT / page).read_text().split())
    assert UNATTENDED in text
    assert not re.search(r"(?i)unattended,? \(?(under )?`?(compost:)?implement`?,", text)


def test_ac28_a_worker_gets_the_build_steps_and_the_scripts_by_full_path_and_not_the_orchestrator():
    brief = page_text("implement/references/task-brief.md")
    how = brief.split("## How to work", 1)[1].split("## Report", 1)[0]
    page = re.search(r"Read <compost's folder>/(\S+) before you write any code", how).group(1)
    assert PLUGIN_ROOT / page == PLUGIN_ROOT / "skills" / BUILD_STEPS and (PLUGIN_ROOT / page).is_file()
    assert "says ${CLAUDE_PLUGIN_ROOT}, put <compost's folder>" in how and "Don't load compost:implement" in how
    steps = page_text(BUILD_STEPS)
    assert "the folder three levels above the one this page is in" in steps
    assert (PLUGIN_ROOT / "skills" / BUILD_STEPS).parents[3] == PLUGIN_ROOT
    for script in re.findall(r"`([^`]*\b\w+\.py\b[^`]*)`", steps):
        assert "${CLAUDE_PLUGIN_ROOT}/scripts/" in script, f"the build steps run {script!r} with no path"
    assert "is the full path that implement's SKILL.md gives; write it out in every brief" in brief
    assert "compost's folder is `${CLAUDE_PLUGIN_ROOT}`." in page_text("implement/SKILL.md")


def test_ac29_nothing_outside_the_changelog_points_to_the_build_skill():
    root = PLUGIN_ROOT.parent
    gone = re.compile(
        r"compost:build\b|skills/build\b|\.\./build/|\bbuild skill\b|`build`|- \*\*build\*\*|slice, build\b|\bbuild, verify\b",
        re.IGNORECASE,
    )
    # Besides this file, only the test of a skill-drift hit from before it went has to name it.
    kept = {"plugin-dev/tests/test_skill_drift.py", "plugin-dev/tests/test_plugin.py", "plugin/CHANGELOG.md"}
    found = []
    for name in run_git(root, "ls-files").splitlines():
        if name in kept or not (root / name).is_file():
            continue
        text = (root / name).read_bytes().decode(errors="ignore")
        found += [
            f"{name}:{n}: {line.strip()[:120]}" for n, line in enumerate(text.splitlines(), 1) if gone.search(line)
        ]
    assert found == []


def test_ac30_the_changelog_entry_that_removed_build_says_so_first():
    entry = (PLUGIN_ROOT / "CHANGELOG.md").read_text().split("## [0.95.0]", 1)[1].split("\n## [", 1)[0]
    first = next(line for line in entry.splitlines()[1:] if line.strip())
    assert "`compost:build` is gone" in first and "`compost:implement` takes its requests" in first
