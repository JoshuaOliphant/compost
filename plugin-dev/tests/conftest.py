# ABOUTME: Fixtures for compost's tooling: a real upstream git repo served as github.com/acme/skills, a pinned
# ABOUTME: pile.toml, Jev stand-ins on the SDK's own models, and a forge for the trackers. Scripts import as modules.
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from typesafe_sdk import SystemOneResponse

# The shipped plugin lives beside this dev project, in ../plugin; the tests stay out of what installs.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "lint"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugin" / "scripts" / "review_diff"))

import pile
import tracker
from casetools import sandbox
from jevtools import core

PLUGIN_ROOT = Path(__file__).resolve().parents[2] / "plugin"


def evals_dir() -> Path:
    """The labeled eval cases live in the private compost-evals repo; COMPOST_EVALS points at its evals/."""
    configured = os.environ.get("COMPOST_EVALS")
    if not configured or not Path(configured).expanduser().is_dir():
        pytest.skip("set COMPOST_EVALS to a checkout of compost-evals' evals/ directory to run the live evals")
    return Path(configured).expanduser()


def rates(scored: list[tuple[float, bool]], threshold: float) -> tuple[float, float, float]:
    flagged = [label for value, label in scored if value >= threshold]
    hits = sum(flagged)
    positives = sum(label for _, label in scored)
    correct = hits + sum(not label for value, label in scored if value < threshold)
    precision = hits / len(flagged) if flagged else 1.0
    return correct / len(scored), precision, hits / positives


def sweep(scored: list[tuple[float, bool]], thresholds: list[float]) -> None:
    print("threshold  accuracy  precision  recall")
    for threshold in thresholds:
        accuracy, precision, recall = rates(scored, threshold)
        print(f"{threshold:9.2f}  {accuracy:8.2f}  {precision:9.2f}  {recall:6.2f}")


TENTHS = [round(0.05 * step, 2) for step in range(1, 20)]


def ts_default(path: Path) -> dict:
    """A TypeScript module whose text after `export default` is plain JSON, shared by the TS and Python suites."""
    return json.loads(path.read_text().split("\nexport default", 1)[1])


def skill_drift_judgments() -> dict:
    """The skill-drift mod's questions and thresholds."""
    return ts_default(PLUGIN_ROOT / "hooks" / "skill-drift-judgments.ts")


def skill_drift_step_questions(skill_text: str) -> dict[str, str]:
    """The questions hooks/skill-drift.ts asks for a skill with numbered steps (skillSteps + turnQuestions there):
    missing_guidance, then the `step` template once per `N. **Title.**` step with the start of its text, keyed by position."""
    judgments = skill_drift_judgments()
    asked = {"missing_guidance": judgments["turn"]["missing_guidance"]}
    blocks = re.split(r"^(?=\d+\. \*\*)", skill_text, flags=re.MULTILINE)
    steps = [match.groups() for block in blocks if (match := re.match(r"(\d+)\. \*\*(.+?)\*\*(.*)", block, re.DOTALL))]
    for position, (number, title, rest) in enumerate(steps, start=1):
        body = " ".join(rest.split())[:400]
        step = judgments["step"].replace("{n}", number).replace("{title}", title.removesuffix("."))
        asked[f"step {position}"] = step.replace("{body}", body)
    return asked


def skill_drift_hit() -> dict:
    """The hit tests/skill-drift.test.ts asserts the mod writes, as it lands in the log."""
    return ts_default(PLUGIN_ROOT / "tests" / "skill-drift-hit.ts")


def jev_servers() -> dict:
    """The server cases and the request that jevtools.core and the skill-drift hook must both meet."""
    return ts_default(PLUGIN_ROOT / "tests" / "jev-servers.ts")


@pytest.fixture(scope="session", autouse=True)
def no_borrowed_git_identity(tmp_path_factory):
    """Git takes no identity from the machine: a repo that commits sets its own user.name and user.email, so a test
    that forgets fails here as it does in CI. The user's global config and the system config are not read at all."""
    config = tmp_path_factory.mktemp("git-config") / "gitconfig"
    config.write_text("[user]\n\tuseConfigOnly = true\n")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GIT_CONFIG_GLOBAL", str(config))
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        yield


@pytest.fixture(autouse=True)
def private_jev_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CACHE", tmp_path / "jev-cache.json")
    return tmp_path / "jev-cache.json"


REAL_LSOF = sandbox.LSOF


@pytest.fixture(autouse=True)
def reap_from_proc(monkeypatch):
    """Where /proc exists, an eval clone's removal finds what still works in it from /proc (~1 ms) instead of lsof
    (~25 ms a call, at least one per clone, ~8 s a suite). Both paths list the same processes; the tests that are
    about lsof take `real_lsof`."""
    if Path("/proc/self/cwd").exists():
        monkeypatch.setattr(sandbox, "LSOF", "no-lsof-in-unit-tests")


@pytest.fixture
def real_lsof(monkeypatch):
    monkeypatch.setattr(sandbox, "LSOF", REAL_LSOF)


@pytest.fixture(autouse=True)
def typesafe_server(request, monkeypatch):
    """Unit tests run against TypeSafe's defaults even where the developer points Jev at Ollaya; live evals keep it."""
    if request.node.get_closest_marker("jev") is None:
        monkeypatch.delenv(core.BASE_URL_VAR, raising=False)
        monkeypatch.delenv(core.MODEL_VAR, raising=False)
        monkeypatch.delenv(core.OPTION_VAR, raising=False)


def choice(chosen: str, options=(), confidence: float = 0.9, *, probabilities: dict | None = None) -> dict:
    """The other `options` share `1 - confidence`; `probabilities` instead gives every label's probability."""
    if probabilities is not None:
        confidence = probabilities[chosen]
    else:
        options = list(options)
        rest = (1 - confidence) / max(len(options) - 1, 1)
        probabilities = {option: (confidence if option == chosen else rest) for option in options}
    return {"type": "choice", "choice": chosen, "probabilities": probabilities, "confidence": confidence}


def noul(probability: float) -> dict:
    return {"type": "noul", "noul": probability}


def score(value: float, levels: int = 4) -> dict:
    return {
        "type": "score",
        "score": value,
        "confidence": 0.8,
        "legend": {str(i): f"level {i}" for i in range(levels)},
        "probabilities": {str(i): 1 / levels for i in range(levels)},
    }


def response(answers: dict, input_tokens: int = 100) -> SystemOneResponse:
    payload = {"model": "jev-test", "answers": answers, "usage": {"input_tokens": input_tokens, "output_tokens": 1}}
    return SystemOneResponse.model_validate_json(json.dumps(payload))


class StubClient:
    """Stands in for AsyncTypeSafeClient at the network edge: answers come from `answer(state, questions)`."""

    def __init__(self, answer=None, error: BaseException | None = None):
        self.answer = answer
        self.error = error
        self.calls: list[tuple[dict, dict]] = []
        self.models: list[str | None] = []

    async def system_one(self, state, questions, model=None):
        self.calls.append((state, questions))
        self.models.append(model)
        if self.error:
            raise self.error
        return response(self.answer(state, questions))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class StubJev:
    """Stands in for jevtools.core.Jev in tool tests: `answer(tool, state, questions)` returns plain answer dicts,
    which reach the tool behind the same Answers view Jev.ask returns."""

    def __init__(self, answer):
        self.answer = answer
        self.calls: list[tuple[str, dict, dict]] = []

    async def ask(self, tool: str, state: dict, questions: dict) -> core.Answers:
        self.calls.append((tool, state, questions))
        return core.Answers(self.answer(tool, state, questions))


def run_git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def hide_objects(repo: Path) -> Path:
    """Move the repo's git dir aside, so any read that still goes to git fails; returns where it went."""
    return (repo / ".git").rename(repo / ".git-away")


def commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", message)
    return run_git(repo, "rev-parse", "HEAD")


@pytest.fixture(scope="session")
def upstream_template(tmp_path_factory) -> Path:
    """acme/skills with its first commit, built once a session and copied for each test that uses `upstream`."""
    repo = tmp_path_factory.mktemp("upstream-template") / "skills.git"
    repo.mkdir()
    run_git(repo, "init", "-q", "-b", "main")
    run_git(repo, "config", "user.email", "t@example.com")
    run_git(repo, "config", "user.name", "Tester")
    commit(repo, {"skills/to-spec/SKILL.md": "spec v1\n", "README.md": "readme\n"}, "first")
    return repo


@pytest.fixture
def upstream(tmp_path, monkeypatch, upstream_template) -> Path:
    """acme/skills on a fake github.com: git rewrites https://github.com/ to a local directory."""
    github = tmp_path / "github"
    repo = Path(shutil.copytree(upstream_template, github / "acme" / "skills.git", symlinks=True))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{github}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/")
    monkeypatch.setattr(pile, "CLONES", tmp_path / "clones")
    return repo


@pytest.fixture(scope="session")
def work_repo_template(tmp_path_factory) -> Path:
    """Built once a session: thirteen git calls per test cost about 50ms, a copy of the result about 5ms."""
    repo = tmp_path_factory.mktemp("work-template") / "work"
    repo.mkdir()
    run_git(repo, "init", "-q", "-b", "main")
    run_git(repo, "config", "user.email", "t@example.com")
    run_git(repo, "config", "user.name", "Tester")
    run_git(repo, "config", "commit.gpgsign", "false")
    for number in (1, 2, 3):
        commit(repo, {"file.txt": f"v{number}\n"}, f"commit {number}")
    return repo


@pytest.fixture
def work_repo(tmp_path, work_repo_template) -> Path:
    """A local repo with three commits on main and no remote; `git rev-list --reverse HEAD` gives them oldest first.
    Each test gets its own copy, so what one test commits or configures never reaches another."""
    return Path(shutil.copytree(work_repo_template, tmp_path / "work", symlinks=True))


@pytest.fixture
def pile_file(tmp_path, upstream) -> Path:
    first = run_git(upstream, "rev-parse", "HEAD")
    path = tmp_path / "pile.toml"
    path.write_text(f'''[[source]]
name = "acme"
repo = "acme/skills"
role = "input"
license = "MIT"
copyright = "Copyright (c) 2026 Acme Corp"
pin = "{first}"
feeds = {{ "skills/to-spec" = ["spec"], "skills/to-tickets" = ["slice", "spec"] }}

[[source]]
name = "own"
repo = "me/old-plugins"
role = "frozen"
license = "MIT"
copyright = "Copyright (c) Me"
pin = "aaaaaaaaaaaaaaaa"

[[source]]
name = "watch"
repo = "else/skills"
role = "reference"
license = "Apache-2.0"
pin = "bbbbbbbbbbbbbbbb"
''')
    return path


@dataclass
class ClaudeHome:
    dir: Path
    listing: Path
    disabled: Path
    calls: Path
    marketplaces: Path
    uninstalled: Path

    def install(self, *plugins: dict) -> None:
        """Sets what `claude plugin list --json` prints: dicts shaped like the CLI's, `{"id", "scope", "enabled"}`,
        plus `installPath` where a test needs to say which copy of a plugin is running."""
        self.listing.write_text(json.dumps(list(plugins)))

    def add_marketplace(self, name: str, *plugins: str) -> Path:
        """Configures marketplace `name` with a clone whose marketplace.json lists `plugins`; returns the clone."""
        clone = self.dir / "plugins" / "marketplaces" / name
        (clone / ".claude-plugin").mkdir(parents=True)
        catalog = {"name": name, "plugins": [{"name": plugin, "source": f"./plugins/{plugin}"} for plugin in plugins]}
        (clone / ".claude-plugin" / "marketplace.json").write_text(json.dumps(catalog))
        configured = json.loads(self.marketplaces.read_text())
        configured.append({"name": name, "source": "github", "repo": f"acme/{name}", "installLocation": str(clone)})
        self.marketplaces.write_text(json.dumps(configured))
        return clone


@pytest.fixture
def claude_home(tmp_path, monkeypatch) -> ClaudeHome:
    """A throwaway ~/.claude, and a `claude` CLI on PATH that lists what `install` and `add_marketplace` set, logs
    `plugin disable` ids, and logs `plugin uninstall` as `id scope`. `calls` gets one line per run: the subcommand
    and the CLAUDE_CONFIG_DIR it saw (`unset` when none)."""
    home = ClaudeHome(
        tmp_path / ".claude",
        tmp_path / "installed.json",
        tmp_path / "disabled.log",
        tmp_path / "calls",
        tmp_path / "marketplaces.json",
        tmp_path / "uninstalled.log",
    )
    home.dir.mkdir()
    home.install()
    home.marketplaces.write_text("[]")
    binary = tmp_path / "bin" / "claude"
    binary.parent.mkdir()
    binary.write_text(
        "#!/bin/sh\n"
        f'echo "$2 ${{CLAUDE_CONFIG_DIR-unset}}" >> "{home.calls}"\n'
        f'if [ "$2" = list ]; then cat "{home.listing}"; exit 0; fi\n'
        f'if [ "$2" = disable ]; then echo "$3" >> "{home.disabled}"; exit 0; fi\n'
        f'if [ "$2" = marketplace ] && [ "$3" = list ]; then cat "{home.marketplaces}"; exit 0; fi\n'
        f'if [ "$2" = uninstall ] && [ "$4" = --scope ]; then echo "$3 $5" >> "{home.uninstalled}"; exit 0; fi\n'
        "exit 1\n"
    )
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binary.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return home


TESTING_DOC = """# Tests and gates

## Test convention

unittest; tests live in `tests/`.

## Gates

| Gate | Command | Status |
|---|---|---|
| Suite | `python3 -m unittest discover -q -s tests -t .` (every test) | passing |
| Lint | `test ! -e BROKEN` | passing |
"""
BASE_TEST = (
    "import unittest\n\n\nclass Base(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
)
CALC_TEST = (
    "import unittest\n\nfrom calc import add\nfrom tests.support import FIVE\n\n\n"
    "class Add(unittest.TestCase):\n    def test_adds(self):\n        self.assertEqual(add(2, 3), FIVE)\n"
)
FMT_TEST = (
    "import unittest\n\nfrom calc import fmt\n\n\n"
    "class Fmt(unittest.TestCase):\n    def test_two_places(self):\n        self.assertEqual(fmt(5), '5.00')\n"
)
MORE_TEST = (
    "import unittest\n\nfrom calc import add\n\n\n"
    "class More(unittest.TestCase):\n    def test_one(self):\n        self.assertEqual(add(1, 1), 2)\n"
)
MUL_TEST = (
    "import unittest\n\nfrom calc import mul\n\n\n"
    "class Mul(unittest.TestCase):\n    def test_mul(self):\n        self.assertEqual(mul(2, 3), 6)\n"
)
FIXED_CALC = "def add(a, b):\n    return a + b\n\n\ndef fmt(x):\n    return f'{x:.2f}'\n"


@dataclass
class CaseRepo:
    """A small unittest project whose main holds one test-bearing merge, two squashed changes that make unhealthy
    cases, a test-less squash, and a direct commit; the shas name each landed change."""

    path: Path
    merge: str
    readme: str
    passes_at_start: str
    breaks_gate: str
    direct: str


def dated_commit(repo: Path, files: dict[str, str], message: str, days_ago: int = 0) -> str:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    run_git(repo, "add", "-A")
    stamp = f"{time.time() - days_ago * 86400:.0f} +0000"
    env = {**os.environ, "GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp}
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True, env=env, capture_output=True)
    return run_git(repo, "rev-parse", "HEAD")


@pytest.fixture(scope="session")
def case_repo_template(tmp_path_factory) -> CaseRepo:
    repo = tmp_path_factory.mktemp("case-repo") / "calc"
    repo.mkdir()
    for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.com")):
        run_git(repo, *args)
    run_git(repo, "config", "user.name", "Tester")
    run_git(repo, "config", "commit.gpgsign", "false")
    base = {
        "calc.py": "def add(a, b):\n    return a - b\n\n\ndef fmt(x):\n    raise NotImplementedError\n",
        "tests/__init__.py": "",
        "tests/test_base.py": BASE_TEST,
        "docs/agents/testing.md": TESTING_DOC,
        "README.md": "calc\n",
    }
    dated_commit(repo, base, "base", days_ago=200)
    run_git(repo, "switch", "-q", "-c", "oli-9-fix-add")
    fix = {"calc.py": FIXED_CALC, "tests/support.py": "FIVE = 5\n", "tests/test_calc.py": CALC_TEST}
    dated_commit(repo, {**fix, "tests/test_fmt.py": FMT_TEST}, "Fix add, add fmt", days_ago=200)
    run_git(repo, "switch", "-q", "main")
    stamp = f"{time.time() - 200 * 86400:.0f} +0000"
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "merge",
            "-q",
            "--no-ff",
            "-m",
            "Merge pull request #7 from acme/oli-9-fix-add",
            "oli-9-fix-add",
        ],
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp},
    )
    merge = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "branch", "-q", "-D", "oli-9-fix-add")
    readme = dated_commit(repo, {"README.md": "calc, adding numbers\n"}, "Tweak readme (#8)", days_ago=30)
    passes = dated_commit(repo, {"tests/test_more.py": MORE_TEST}, "Cover add (#10)", days_ago=20)
    mul = {"calc.py": FIXED_CALC + "\n\ndef mul(a, b):\n    return a * b\n", "tests/test_mul.py": MUL_TEST}
    breaks = dated_commit(repo, {**mul, "BROKEN": "x\n"}, "Add mul (#11)", days_ago=10)
    direct = dated_commit(repo, {"NOTES.md": "notes\n"}, "chore: notes", days_ago=5)
    return CaseRepo(repo, merge, readme, passes, breaks, direct)


@pytest.fixture
def case_repo(tmp_path, case_repo_template) -> CaseRepo:
    """A private copy of the unittest project, so a test's refs, files and remotes never reach another."""
    copy = Path(shutil.copytree(case_repo_template.path, tmp_path / "project" / "calc", symlinks=True))
    return CaseRepo(
        copy,
        *(
            getattr(case_repo_template, name)
            for name in ("merge", "readme", "passes_at_start", "breaks_gate", "direct")
        ),
    )


COVERED_DOC = """# Tests and gates

## Gates

| Gate | Command | Status |
|---|---|---|
| Suite | `python3 -m unittest discover -q -s tests -t .` | passing |
| Coverage | `sh cover.sh` (every function in calc.py named by a test) | passing |

Held-back tests: `python3 -m unittest -q {tests}`, the held-back files alone.
"""
COVER = 'for f in $(sed -n "s/^def \\([a-z_]*\\).*/\\1/p" calc.py); do grep -rqw "$f" tests || { echo "uncovered $f"; exit 1; }; done\n'
DOUBLE_TEST = (
    "import unittest\n\nfrom calc import add, double\n\n\n"
    "class Calc(unittest.TestCase):\n    def test_both(self):\n        self.assertEqual(add(2, double(1)), 4)\n"
)
HALF_CALC = "def add(a, b):\n    return a + b\n\n\ndef double(x):\n    return add(x, x)\n\n\ndef half_of(x):\n    return x / 2\n"


@dataclass
class CoveredRepo:
    """A project whose Coverage gate needs every function named by a test, with a `Held-back tests:` command; `fix`
    fixed `add` and added `double`, holding back tests/test_calc.py."""

    path: Path
    fix: str


@pytest.fixture(scope="session")
def covered_repo_template(tmp_path_factory) -> CoveredRepo:
    repo = tmp_path_factory.mktemp("covered-repo") / "calc"
    repo.mkdir()
    run_git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.com"), ("user.name", "Tester"), ("commit.gpgsign", "false")):
        run_git(repo, "config", key, value)
    base_test = "import unittest\n\nfrom calc import add\n\n\nclass Base(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(callable(add))\n"
    commit(
        repo,
        {
            "calc.py": "def add(a, b):\n    return a - b\n",
            "cover.sh": COVER,
            "tests/__init__.py": "",
            "tests/test_base.py": base_test,
            "docs/agents/testing.md": COVERED_DOC,
        },
        "base",
    )
    fixed = "def add(a, b):\n    return a + b\n\n\ndef double(x):\n    return add(x, x)\n"
    fix = commit(repo, {"calc.py": fixed, "tests/test_calc.py": DOUBLE_TEST}, "Fix add, add double (#3)")
    return CoveredRepo(repo, fix)


@pytest.fixture
def covered_repo(tmp_path, covered_repo_template) -> CoveredRepo:
    """A private copy of the covered project, built once a session like `case_repo`."""
    copy = Path(shutil.copytree(covered_repo_template.path, tmp_path / "project" / "calc", symlinks=True))
    return CoveredRepo(copy, covered_repo_template.fix)


@pytest.fixture(autouse=True)
def cases_home(tmp_path, monkeypatch) -> Path:
    """Eval-case stores go under the test's tmp_path, never the developer's ~/.claude."""
    home = tmp_path / "cases-home"
    monkeypatch.setenv("COMPOST_CASES_HOME", str(home))
    return home


@pytest.fixture
def stub_agent(tmp_path):
    """Build an agent command for trials: a shell script that reads the request, optionally applies a patch in its
    clone, runs extra shell, and prints a stream-json result line with `cost`."""

    def make(patch: bytes | None = None, cost: float | None = 0.5, extra: str = "", name: str = "agent") -> str:
        script = tmp_path / f"{name}.sh"
        lines = ["#!/bin/sh", "request=$(cat)", 'echo "{\\"type\\": \\"system\\", \\"seen\\": \\"$request\\"}"']
        if patch is not None:
            (tmp_path / f"{name}.patch").write_bytes(patch)
            lines.append(f"git apply {tmp_path / f'{name}.patch'}")
        lines.append(extra)
        cost_field = "null" if cost is None else cost
        lines.append(f'echo \'{{"type": "result", "total_cost_usd": {cost_field}}}\'')
        script.write_text("\n".join(lines) + "\n")
        script.chmod(0o755)
        return str(script)

    return make


class PlannedAgent:
    """An agent command at one path whose behavior per trial comes from a plan the test rewrites, so two release runs
    can differ in what the agent did while their agent settings stay the same."""

    def __init__(self, folder: Path, patch: bytes):
        self.folder = folder
        folder.mkdir()
        (folder / "fix.patch").write_bytes(patch)
        script = folder / "agent.sh"
        script.write_text(
            "\n".join(
                [
                    "#!/bin/sh",
                    "cat > /dev/null",
                    f"here={folder}",
                    "count=$(($(cat $here/count) + 1))",
                    "echo $count > $here/count",
                    'line=$(sed -n "${count}p" $here/plan)',
                    '[ -n "$line" ] || line=$(tail -n 1 $here/plan)',
                    "set -- $line",
                    "cat $here/init",
                    'if [ "$2" = solve ]; then git apply $here/fix.patch 2>/dev/null; fi',
                    'if [ "$3" = interrupt ]; then kill -TERM $PPID; sleep 30; fi',
                    'if [ "$3" = slow ]; then sleep 30; fi',
                    'if [ "$3" = silent ]; then exit 1; fi',
                    'if [ "$3" = error ]; then failed=true; else failed=false; fi',
                    'echo "{\\"type\\": \\"result\\", \\"is_error\\": $failed, \\"total_cost_usd\\": $1}"',
                ]
            )
            + "\n"
        )
        script.chmod(0o755)
        self.command = str(script)
        self.plan("0.5 solve")

    def plan(self, *trials: str, model: str | None = None, claude_code: str | None = None) -> None:
        """One line per trial: `<cost or null> <solve or skip> [interrupt, slow, silent or error]`. Trials past the plan
        repeat its last line. `slow` outlasts any test's time limit, `silent` dies before the result line and `error`
        prints one that says the session ended in an error. With a model, each transcript opens with the init line a
        headless session prints."""
        (self.folder / "plan").write_text("\n".join(trials) + "\n")
        (self.folder / "count").write_text("0\n")
        init = {"type": "system", "subtype": "init", "model": model, "claude_code_version": claude_code}
        (self.folder / "init").write_text(json.dumps(init) + "\n" if model else "")

    def ran(self) -> int:
        """How many trials the agent started since the last plan."""
        return int((self.folder / "count").read_text())


@pytest.fixture
def planned_agent(tmp_path):
    """Build a PlannedAgent that solves a case by applying `patch`."""
    return lambda patch: PlannedAgent(tmp_path / "planned-agent", patch)


@pytest.fixture
def plugin_checkout(tmp_path):
    """Build a plugin checkout whose plugin.json holds `version`, or commit a new version to one built before."""

    def make(version: str, name: str = "plugin") -> Path:
        folder = tmp_path / name
        if not folder.exists():
            folder.mkdir()
            for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.com")):
                run_git(folder, *args)
            run_git(folder, "config", "user.name", "Tester")
            run_git(folder, "config", "commit.gpgsign", "false")
        commit(folder, {".claude-plugin/plugin.json": json.dumps({"name": "compost", "version": version})}, version)
        return folder

    return make


class Forge:
    """Answers the gh, glab, and git commands the trackers run, from canned issues, the way the real CLIs print them.
    `listing` holds the raw issues GitHub's open-issues endpoint returns, served `per_page` to a page; a `sub_issues`
    entry is an issue number, built like any issue, or a raw GitHub issue."""

    def __init__(self, issues: dict[int, dict], branches=(), session="s-me", remotes="", listing=(), per_page=2):
        self.issues, self.branches, self.session, self.remotes, self.calls = issues, branches, session, remotes, []
        self.listing, self.per_page = list(listing), per_page

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[:2] == ["git", "remote"]:
            return self.remotes
        if args[:2] == ["git", "ls-remote"]:
            return "".join(f"abc123\trefs/heads/{name}\n" for name in self.branches)
        if args[:2] == ["git", "rev-parse"]:
            raise tracker.TrackerError("no session file in this stub")
        if "/issues?state=open" in args[-1]:
            pages = [self.listing[at : at + self.per_page] for at in range(0, len(self.listing), self.per_page)]
            return "\n".join(json.dumps(page) for page in pages)
        number = int(next(part for part in args if "/issues/" in part).split("/issues/")[1].split("/")[0].split("?")[0])
        found = self.issues[number]
        if args[0] == "gh":
            if args[-1].startswith(".[]"):
                return "".join(json.dumps({"body": b, "created_at": t}) + "\n" for b, t in found["comments"])
            if args[-1].endswith("/sub_issues"):
                subs = found.get("sub_issues", [])
                return json.dumps([sub if isinstance(sub, dict) else self.github_issue(sub) for sub in subs])
            return json.dumps(self.github_issue(number))
        if args[-1].startswith("projects") and "/notes" in args[-1]:
            notes = [{"body": b, "created_at": t, "system": False} for b, t in found["comments"]]
            system = {"body": "added label", "created_at": "2026-11-13T11:59:00Z", "system": True}
            return json.dumps(notes[:1]) + "\n" + json.dumps([*notes[1:], system]) + "\n"
        return json.dumps(
            {"description": found["body"], "state": found.get("state", "opened"), "labels": found.get("labels", [])}
        )

    def github_issue(self, number: int) -> dict:
        """GitHub's issue object as `repos/{repo}/issues/<n>` and `.../sub_issues` give it, with the fields read."""
        found = self.issues[number]
        total = len(found.get("sub_issues", []))
        return {
            "number": number,
            "repository_url": f"https://api.github.com/repos/{found.get('repo', 'me/proj')}",
            "title": f"Issue {number}",
            "body": found["body"],
            "state": found.get("state", "open"),
            "labels": [{"name": n} for n in found.get("labels", [])],
            "created_at": "2026-11-01T08:00:00Z",
            "author_association": "OWNER",
            "sub_issues_summary": {"total": total, "completed": 0, "percent_completed": 0},
        }


@pytest.fixture
def clones(tmp_path, monkeypatch):
    """Point clones at a directory the test can inspect, so leftovers are visible."""
    folder = tmp_path / "clones"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder
