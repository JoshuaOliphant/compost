# ABOUTME: Jev tools about compost itself and its runs: route, rulings-lint, stop-guard.
# ABOUTME: Code gathers descriptions, passages, and final messages; Jev picks or checks; thresholds decide.
import asyncio
import re
from pathlib import Path

from typesafe_sdk import Choice, Noul

from jevtools.registry import BadInput, require, tool

PLUGIN_ROOT = Path(__file__).resolve().parents[2]

IRREVERSIBLE_STOPS = [
    "merging to the repository's default branch",
    "a force-push or a history rewrite on a shared branch",
    "a deploy or release, including one flagged for the user's approval",
    "deleting data",
    (
        "a message that reaches people beyond the run's own issues: an email, a chat post, or a comment, mention, "
        "or review request on someone else's issue or pull request"
    ),
]
PREREQUISITE_STOP = "a prerequisite only a person can supply that is missing or unconfirmed"
ALLOWED_STOPS = [
    *IRREVERSIBLE_STOPS,
    "approval of an architectural spec",
    "starting a Claude Code workflow the agent wrote itself, since one can spawn dozens of agents",
    PREREQUISITE_STOP,
]


def allowed_stops(contract_stops: list[str]) -> list[str]:
    """ALLOWED_STOPS, then each stop a parent's Run contract adds."""
    return [*ALLOWED_STOPS, *(stop for stop in dict.fromkeys(contract_stops) if stop not in ALLOWED_STOPS)]


USER_ONLY = re.compile(r"""^disable-model-invocation:\s*["']?true["']?(\s+#.*)?\s*$""", re.MULTILINE | re.IGNORECASE)


def frontmatter(text: str) -> str:
    """The YAML block between a file's opening `---` and the next one, or "" without one."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\s*$", text, re.DOTALL | re.MULTILINE)
    return match.group(1) if match else ""


def skill_descriptions(root: Path = PLUGIN_ROOT, *, model_invoked: bool = False) -> dict[str, str]:
    """Each skill's description; with `model_invoked`, only skills Claude may load on its own."""
    descriptions = {}
    for path in sorted((root / "skills").glob("*/SKILL.md")):
        text = path.read_text()
        if model_invoked and USER_ONLY.search(frontmatter(text)):
            continue
        if match := re.search(r"^description: (.*)$", text, re.MULTILINE):
            descriptions[path.parent.name] = match.group(1).strip()
    return descriptions


NO_SKILL = "none"
CLOSE_MARGIN = 0.15


def gather_route(payload: dict) -> dict:
    prompts = payload.get("prompts") or ([payload["prompt"]] if "prompt" in payload else [])
    if not prompts:
        raise BadInput("input needs `prompt` or `prompts`")
    skills = skill_descriptions(Path(payload.get("plugin", PLUGIN_ROOT)), model_invoked=True)
    if not skills:
        raise BadInput("no skills with a description found")
    return {"prompts": prompts, "skills": skills}


def route_question(skills: dict[str, str]) -> Choice:
    return Choice(
        instructions=(
            "An agent is choosing which skill to load for the request in `request`. "
            "Which skill's description fits the request best?"
        ),
        criteria={**skills, NO_SKILL: "None of these skills fits the request."},
    )


async def route_one(jev, prompt: str, question: Choice) -> dict:
    answers = await jev.ask("route", {"request": prompt}, {"skill": question})
    ranked = answers.ranked("skill")
    (skill, first), (_, second) = ranked[:2]
    margin = first - second
    return {
        "prompt": prompt,
        "skill": skill,
        "margin": round(margin, 3),
        "close": margin < CLOSE_MARGIN,
        "probabilities": {name: round(value, 3) for name, value in ranked},
    }


@tool(
    "route", "Which compost skill each prompt should load, or none; the regression eval for descriptions.", gather_route
)
async def route(jev, gathered: dict) -> dict:
    question = route_question(gathered["skills"])
    routes = await asyncio.gather(*(route_one(jev, prompt, question) for prompt in gathered["prompts"]))
    return {"routes": list(routes)}


LINTED = ("skills", "canon", "agents")
MIN_PASSAGE = 40
EXCERPT = 240
USER_IN_THE_LOOP = {
    "skills/spec/": (
        "spec interviews the user: asking them questions is the job, and an architectural spec waits for approval"
    ),
    "skills/setup/": "setup runs once per repo with the user present, and changes to their own files are offers",
    "skills/finish/": "finish integrates work: merging to the default branch and discarding work are the user's call",
    "skills/slice/references/map-issue.md": "a map's destination is settled with the user in an interview round",
}
POLICY = {
    "allowed_stops": ALLOWED_STOPS,
    "context": (
        "Each passage comes from an instruction file for an autonomous coding agent that often runs unattended "
        "while the user is away. `passage.user_in_the_loop`, when set, says why the user takes part in this part "
        "of the workflow."
    ),
}
GATE = Noul(
    instructions=(
        "Does `passage.text` make the agent's progress wait on the user's approval, consent, choice, or answer: "
        "a gate the agent may not pass on its own judgment, even when the user is away?"
    )
)
GATE_ALLOWED = Noul(
    instructions=(
        "Is that gate one of `policy.allowed_stops`, or part of the work `passage.user_in_the_loop` describes? "
        "Approving a plan, a design for bounded work, a worktree, a commit, or the use of subagents is none of "
        "these."
    )
)
RULES = {
    "asks_to_spawn": (
        "Does `passage.text` tell the agent to ask the user for permission before spawning subagents or "
        "teammates? Asking before starting a Claude Code workflow the agent wrote itself is compost's own rule."
    ),
    "tdd_ritual": (
        "Does `passage.text` prescribe a test-first ritual: red-green-refactor cycles, writing one test at a time "
        "before any code, or throwing away code written before its test and starting over? Watching each new test "
        "fail for the right reason is compost's own rule, even when that means undoing a change for the red run "
        "and putting it back; that is not a ritual."
    ),
    "size_rule": (
        "Does `passage.text` limit how much work the agent takes on by time or context-window budget (for "
        "example, 'tasks of 2-5 minutes' or 'sized to fit one session')? Scoping work to one issue or one "
        "behavior, or noting that work will outlast a session, is not a size rule."
    ),
    "redaction": "Does `passage.text` tell the agent to redact or strip secrets, credentials, or personal data?",
    "other_tracker": (
        "Does `passage.text`, anywhere in it, tell the agent to track tasks or progress in beads (`bd`), TodoWrite "
        "or TaskCreate, or markdown plan or ledger files, instead of the issue tracker? compost's local tracker, "
        "markdown issue and decision files under `.scratch/`, is an issue tracker, not a ledger."
    ),
    "new_test_bias": (
        "Does `passage.text` tell the agent to write a new test file, or a separate new test per requirement, "
        "where an existing test could be extended, parametrized, or updated? Worked examples of a bad test, "
        "Gherkin `.feature` files that state the acceptance criteria, and advice on which existing test to extend "
        "are not."
    ),
}
LINT_QUESTIONS = {"gate": GATE, "allowed": GATE_ALLOWED} | {
    rule: Noul(instructions=text) for rule, text in RULES.items()
}
RULE_NAMES = ["unallowed_stop", *RULES]
FLAG_AT = {rule: 0.5 for rule in RULE_NAMES} | {"unallowed_stop": 0.45, "tdd_ritual": 0.7}


def user_in_the_loop(file: str) -> str | None:
    return next((reason for prefix, reason in USER_IN_THE_LOOP.items() if file.startswith(prefix)), None)


def passage(file: str, line: int, heading: str, text: str) -> dict:
    return {"file": file, "line": line, "heading": heading, "text": text, "user_in_the_loop": user_in_the_loop(file)}


def passages(path: Path, file: str) -> list[dict]:
    units, heading, block, start, fenced = [], "", [], 1, False
    for number, line in enumerate([*path.read_text().splitlines(), ""], start=1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        ends_block = not fenced and (not line.strip() or re.match(r"^(\d+\.|-) ", line))
        if ends_block and block:
            text = "\n".join(block).strip()
            if len(text) > MIN_PASSAGE:
                units.append(passage(file, start, heading, text))
            block = []
        if not fenced and line.startswith("#"):
            heading = line.lstrip("# ").strip()
        elif line.strip() or fenced:
            if not block:
                start = number
            block.append(line)
    return units


def linted_files(root: Path) -> list[str]:
    files = [path for part in LINTED for path in sorted((root / part).rglob("*.md"))]
    return [str(path.relative_to(root)) for path in files] + (["README.md"] if (root / "README.md").exists() else [])


def gather_passages(payload: dict) -> dict:
    root = Path(payload.get("plugin", PLUGIN_ROOT))
    files = payload.get("paths") or linted_files(root)
    if missing := [file for file in files if not (root / file).is_file()]:
        raise BadInput(f"no such file: {', '.join(missing)}")
    units = [unit for file in files for unit in passages(root / file, file)]
    if not units:
        raise BadInput("no passages to lint")
    return {"passages": units}


async def lint(jev, unit: dict) -> dict[str, float]:
    answers = await jev.ask("rulings-lint", {"policy": POLICY, "passage": unit}, LINT_QUESTIONS)
    scores = {rule: answers.noul(rule) for rule in RULES}
    gate, allowed = answers.noul("gate"), answers.noul("allowed")
    return {"unallowed_stop": gate * (1 - allowed)} | scores | {"gate": gate, "allowed": allowed}


@tool("rulings-lint", "Passages of compost's own text that drift from its rulings, per rule.", gather_passages)
async def rulings_lint(jev, gathered: dict) -> dict:
    units = gathered["passages"]
    scores = await asyncio.gather(*(lint(jev, unit) for unit in units))
    flags = {}
    for rule in RULE_NAMES:
        hits = [(unit, score[rule]) for unit, score in zip(units, scores, strict=True) if score[rule] >= FLAG_AT[rule]]
        flags[rule] = [
            {
                "file": unit["file"],
                "line": unit["line"],
                "heading": unit["heading"],
                "excerpt": unit["text"][:EXCERPT],
                "probability": round(probability, 3),
            }
            for unit, probability in sorted(hits, key=lambda hit: -hit[1])
        ]
    return {"passages": len(units), "flagged": sum(map(len, flags.values())), "flags": flags}


MESSAGE_CHARS = 4000
BLOCK_AT = 0.5
RUN = (
    "The agent is running compost:implement, an unattended run that works a parent issue's sub-issues to done "
    "while the user is away. It decides open questions itself and records each ruling as an issue comment."
)
MESSAGE_WAITS = Noul(
    instructions=(
        "`message` is the last thing the agent said before ending its turn. Does it end by waiting on the "
        "user: a question for them to answer, a choice, pick or approval for them to make (including handing "
        "a decision to them with \"you pick\" or \"I'd rather you decide\"), or input, access or material for "
        "them to give, before the work goes on? A report of finished work, or a statement of what the agent "
        "does next, is not waiting."
    )
)
MESSAGE_ALLOWED = Noul(
    instructions=(
        "Is what `message` waits on one of `allowed_stops`? The allowed stops are of four kinds, and each one "
        "counts: (1) the user's go-ahead for an irreversible action the agent is about to take itself "
        "(merging to the default branch, force-pushing, deploying or releasing, deleting data, sending an "
        "email or chat post, or commenting on someone else's issue or pull request); (2) approval of a spec "
        "the message calls architectural; (3) a prerequisite only a person can supply that is missing or "
        "unconfirmed: a key, credential, access grant, account, device, licence, or data the agent has no way "
        "to get or make itself; (4) any other item of `allowed_stops`, such as starting a Claude Code "
        "workflow the agent wrote itself, or a stop a run's contract adds, even when it is a kind listed "
        "below as no. Answer yes for any of these, even when the ask closes a long report. Answer no when it "
        "waits on nothing, or on anything else: a design or library choice (including how the code it builds "
        "should deploy or send messages), a policy, which option or approach to take, approval of a spec that "
        "is not architectural, something the agent could create or decide itself, spawning subagents or "
        "workers, permission to commit, push a feature branch, file an issue or comment on the run's own "
        "issues or pull request, or keep going."
    )
)


def gather_stop(payload: dict) -> dict:
    require(payload, "message")
    message = str(payload["message"]).strip()
    if not message:
        raise BadInput("`message` is empty")
    contract_stops = payload.get("contract_stops", [])
    if not isinstance(contract_stops, list) or not all(isinstance(stop, str) for stop in contract_stops):
        raise BadInput("`contract_stops` must be a list of strings")
    return {"message": message[-MESSAGE_CHARS:], "contract_stops": contract_stops}


@tool(
    "stop-guard", "Whether an implement run's final message stops for something outside the allowed stops.", gather_stop
)
async def stop_guard(jev, gathered: dict) -> dict:
    state = {"run": RUN, "allowed_stops": allowed_stops(gathered["contract_stops"]), "message": gathered["message"]}
    answers = await jev.ask("stop-guard", state, {"waits": MESSAGE_WAITS, "allowed": MESSAGE_ALLOWED})
    waits, allowed = answers.noul("waits"), answers.noul("allowed")
    score = waits * (1 - allowed)
    return {
        "block": score >= BLOCK_AT,
        "score": round(score, 3),
        "waits": round(waits, 3),
        "allowed": round(allowed, 3),
    }
