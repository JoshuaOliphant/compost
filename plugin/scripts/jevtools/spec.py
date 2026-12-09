# ABOUTME: Jev tools for specs and decisions: question-value, adr-worthy.
# ABOUTME: Code builds the questions and applies the spec skill's rules; Jev only grades what code hands it.
import asyncio

from typesafe_sdk import Noul, Score

from jevtools.registry import BadInput, tool

VALUE_LEVELS = [
    (
        "The answer changes nothing that gets built: wording, naming, a preference nobody would notice, or a choice "
        "the code, the docs, or the request already make."
    ),
    "The answer changes a detail inside one behavior: a message, a default value, a limit, a format.",
    (
        "The answer changes which behaviors get built: it adds, removes, or reshapes an acceptance criterion or a "
        "flow a user sees."
    ),
    (
        "The answer changes the architecture or the scope: which components exist, how they fit together, an "
        "interface others depend on, or whether a whole part of the request is in or out."
    ),
]
ASK_VALUE = 1.7
ROUND_SIZE = 5

ADR_TESTS = {
    "hard_to_reverse": Noul(
        instructions=(
            "`ruling` is a decision made while building software. Would changing this decision later cost "
            "something real: a migration, rework across many places, lost data, or breaking the people or code "
            "that depend on it? Answer no when it can be undone by editing a line, a setting, or one small module."
        )
    ),
    "surprising": Noul(
        instructions=(
            "`ruling` is a decision made while building software. Would a capable engineer who later reads the "
            "code or the repo, without this record, wonder why it was done this way or be tempted to 'fix' it, "
            "because it departs from the obvious path or rests on a constraint the code does not show?"
        )
    ),
    "trade_off": Noul(
        instructions=(
            "`ruling` is a decision made while building software. Were there genuine alternatives, each viable, "
            "with this one picked over them for specific reasons? Answer no when it was the only sensible option "
            "or the alternatives were not seriously on the table."
        )
    ),
}
ADR_THRESHOLDS = {"hard_to_reverse": 0.65, "surprising": 0.5, "trade_off": 0.6}


def items_of(payload: dict, single: str, plural: str) -> list:
    items = payload.get(plural) or ([payload[single]] if single in payload else [])
    if not items or not isinstance(items, list):
        raise BadInput(f"input needs `{single}` or a non-empty `{plural}` list")
    return items


def text_of(item, field: str, where: str) -> str:
    value = item.get(field) if isinstance(item, dict) else item
    if not isinstance(value, str) or not value.strip():
        raise BadInput(f"{where} needs a non-empty `{field}`")
    return value


def gather_questions(payload: dict) -> dict:
    request = text_of(payload, "request", "input")
    questions = []
    for number, item in enumerate(items_of(payload, "question", "questions"), start=1):
        entry = item if isinstance(item, dict) else {"question": item}
        questions.append(
            {
                "id": str(entry.get("id", f"Q{number}")),
                "question": text_of(entry, "question", "each question"),
                "options": list(entry.get("options", [])),
                "frontier": bool(entry.get("frontier", True)),
            }
        )
    return {"request": request, "questions": questions, "round_size": int(payload.get("round_size", ROUND_SIZE))}


def value_question(index: int) -> Score:
    return Score(
        instructions=(
            f"`request` is what a user asked for. `questions[{index}]` is one question a developer might ask the "
            "user before building it, with the options the answer could take. How much would the user's answer "
            "change what gets built?"
        ),
        criteria=VALUE_LEVELS,
    )


@tool(
    "question-value",
    "Score how much each interview question's answer changes what gets built, and pick the round to ask.",
    gather_questions,
)
async def question_value(jev, gathered: dict) -> dict:
    questions = gathered["questions"]
    state = {
        "request": gathered["request"],
        "questions": [{"question": q["question"], "options": q["options"]} for q in questions],
    }
    answers = await jev.ask("question-value", state, {f"q{i}": value_question(i) for i in range(len(questions))})
    scored = [
        {
            "id": q["id"],
            "question": q["question"],
            "value": round(answers.score(f"q{i}"), 3),
            "probabilities": answers.probabilities(f"q{i}"),
            "frontier": q["frontier"],
        }
        for i, q in enumerate(questions)
    ]
    ranked = sorted(scored, key=lambda q: (not q["frontier"], -q["value"]))
    asked = 0
    for question in ranked:
        if not question["frontier"]:
            question["decision"] = "later"
        elif question["value"] < ASK_VALUE:
            question["decision"] = "assume"
        elif asked < gathered["round_size"]:
            question["decision"] = "ask"
            asked += 1
        else:
            question["decision"] = "next-round"
    return {"round": [q["id"] for q in ranked if q["decision"] == "ask"], "questions": ranked}


def gather_rulings(payload: dict) -> dict:
    rulings = []
    for item in items_of(payload, "ruling", "rulings"):
        entry = item if isinstance(item, dict) else {"what": item}
        text_of(entry, "what", "each ruling")
        rulings.append(entry)
    return {"rulings": rulings}


async def weigh(jev, ruling: dict) -> dict:
    answers = await jev.ask("adr-worthy", {"ruling": ruling}, ADR_TESTS)
    tests = {name: round(answers.noul(name), 3) for name in ADR_TESTS}
    return {"what": ruling["what"], **tests, "offer_adr": all(tests[name] >= ADR_THRESHOLDS[name] for name in tests)}


@tool(
    "adr-worthy",
    "Whether a ruling deserves an ADR: hard to reverse, surprising, and a real trade-off, all three.",
    gather_rulings,
)
async def adr_worthy(jev, gathered: dict) -> dict:
    weighed = await asyncio.gather(*(weigh(jev, ruling) for ruling in gathered["rulings"]))
    return {"rulings": list(weighed)}
