# ABOUTME: Jev tools for review: canon-pick (which canon essays a change needs) and locate (the line a claim is about).
# ABOUTME: Code gathers the change and the numbered lines; Jev picks; thresholds below decide.
import asyncio
import subprocess
from pathlib import Path

from typesafe_sdk import Choice, Noul, NoulCriteria

from jevtools import core
from jevtools.registry import BadInput, require, tool

CANON = Path(__file__).resolve().parents[2] / "canon"
CHANGE_CHARS = 8000
DOCUMENT_CHARS = 90_000
MAX_PICKS = 3

CANON_PICK = 0.15
FOUND = 0.7

NO_ESSAY = "none"


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise BadInput(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def essay_heads(canon: Path) -> dict[str, dict]:
    heads = {}
    for path in sorted(canon.glob("*.md")):
        if path.name == "README.md":
            continue
        lines = path.read_text().splitlines()
        title = lines[0].removeprefix("# ").strip()
        body = "\n".join(lines[1:]).strip()
        heads[path.stem] = {"title": title, "opening": body.split("\n\n", 1)[0].replace("\n", " ")}
    return heads


def change_summary(repo: Path, base: str, head: str) -> str:
    messages = git(repo, "log", "--format=%s%n%b", f"{base}..{head}").strip()
    stat = git(repo, "diff", "--stat", f"{base}...{head}").strip()
    diff = git(repo, "diff", f"{base}...{head}")
    return f"{messages}\n\n{stat}\n\n{diff}"[:CHANGE_CHARS]


def gather_change(payload: dict) -> dict:
    if "summary" in payload:
        summary = payload["summary"]
    elif "base" in payload:
        summary = change_summary(Path(payload.get("repo", ".")), payload["base"], payload.get("head", "HEAD"))
    else:
        raise BadInput("input needs `summary` or `base`")
    essays = essay_heads(Path(payload.get("canon", CANON)))
    if not essays:
        raise BadInput("no canon essays found")
    return {"change": summary, "essays": essays}


def essay_question(essays: dict[str, dict]) -> Choice:
    options = {stem: f"{head['title']}: {head['opening']}" for stem, head in essays.items()}
    options[NO_ESSAY] = "No essay: the change is routine and none of these principles is at stake."
    return Choice(
        instructions=(
            "`change` summarizes a code change about to be reviewed. Each option is a short essay on an engineering "
            "principle. Which essay's warning is most at stake in this change, the one a reviewer should read first?"
        ),
        criteria=options,
    )


@tool(
    "canon-pick",
    "The canon essays (at most three) a reviewer of this change should load, most at stake first.",
    gather_change,
)
async def canon_pick(jev, gathered: dict) -> dict:
    answers = await jev.ask("canon-pick", {"change": gathered["change"]}, {"essay": essay_question(gathered["essays"])})
    ranked = [(stem, round(value, 3)) for stem, value in answers.ranked("essay")]
    picks = [
        {"essay": f"{stem}.md", "title": gathered["essays"][stem]["title"], "probability": probability}
        for stem, probability in ranked
        if stem != NO_ESSAY and probability >= CANON_PICK
    ][:MAX_PICKS]
    return {"essays": picks, "probabilities": dict(ranked)}


def numbered_lines(repo: Path, query: dict) -> list[tuple[int, str]]:
    require(query, "claim", "file")
    path = repo / query["file"]
    if not path.is_file():
        raise BadInput(f"no such file: {query['file']}")
    lines = path.read_text(errors="replace").splitlines()
    start = query.get("start", 1)
    end = query.get("end", len(lines))
    selected = [(number, lines[number - 1]) for number in range(max(start, 1), min(end, len(lines)) + 1)]
    if not selected:
        raise BadInput(f"{query['file']} has no lines in {start}..{end}")
    if len(selected) > core.CHOICE_LIMIT * core.CHOICE_LIMIT or sum(len(text) for _, text in selected) > DOCUMENT_CHARS:
        raise BadInput(f"{query['file']} is too long to search; pass `start` and `end`")
    return selected


def gather_queries(payload: dict) -> dict:
    queries = payload.get("queries") or ([payload] if "claim" in payload else [])
    if not queries:
        raise BadInput("input needs `claim` and `file`, or `queries`")
    repo = Path(payload.get("repo", "."))
    gathered = []
    for query in queries:
        lines = numbered_lines(repo, query)
        gathered.append({"claim": query["claim"], "file": query["file"], "lines": lines})
    return {"queries": gathered}


def document(lines: list[tuple[int, str]]) -> str:
    return "\n".join(f"L{number}| {text}" for number, text in lines)


def windows(ids: list[str]) -> dict[str, list[str]]:
    return {f"{part[0]}-{part[-1]}": part for part in core.parts(ids)}


def where_question(options: list[str], unit: str) -> Choice:
    return Choice(
        instructions=(
            f"Each line of `document` starts with its id. Which {unit} holds the line that `claim` is about: the "
            "line a reviewer would cite for it, where the thing it names is stated or done?"
        ),
        criteria=dict.fromkeys(options),
    )


EXISTS = Noul(
    instructions="Does any line of `document` state, implement, or directly address what `claim` is about?",
    criteria=NoulCriteria(
        true="At least one line states, implements, or directly addresses it",
        false="No line of the document addresses it",
    ),
)


async def find(jev, query: dict) -> dict:
    base_state = {"claim": query["claim"], "file": query["file"]}
    ids, narrowed = await core.narrow(
        jev,
        "locate/window",
        {**base_state, "document": document(query["lines"])},
        windows([f"L{number}" for number, _ in query["lines"]]),
        lambda groups: where_question(list(groups), "range of line ids"),
        also={"exists": EXISTS},
    )
    kept = set(ids)
    lines = [(number, text) for number, text in query["lines"] if f"L{number}" in kept]
    questions = {"line": where_question(ids, "line id")}
    if narrowed is None:
        questions["exists"] = EXISTS
    answers = await jev.ask("locate", {**base_state, "document": document(lines)}, questions)
    exists = (narrowed or answers).noul("exists")
    ranked = answers.ranked("line", core.ALTERNATIVES + 1)
    texts = dict(lines)
    best, probability = ranked[0]
    return {
        "claim": query["claim"],
        "file": query["file"],
        "line": int(best[1:]),
        "text": texts[int(best[1:])],
        "probability": round(probability, 3),
        "exists": round(exists, 3),
        "found": exists >= FOUND,
        "alternatives": [{"line": int(name[1:]), "probability": round(value, 3)} for name, value in ranked[1:]],
    }


@tool(
    "locate",
    "The line of a file that a claim or question is about, and whether the file addresses it at all.",
    gather_queries,
)
async def locate(jev, gathered: dict) -> dict:
    return {"locations": list(await asyncio.gather(*(find(jev, query) for query in gathered["queries"])))}
