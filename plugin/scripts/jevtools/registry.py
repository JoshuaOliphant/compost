# ABOUTME: The table of compost's Jev tools, each a gather step (reads the repo, no Jev) and a judge step (asks Jev,
# ABOUTME: thresholds in code), looked up by name; plus the bad-input error and exit 2 every Jev script shares.
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


# Skills read exit 2 from any Jev script as "the call was malformed".
EXIT_BAD_INPUT = 2


class BadInput(Exception):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    summary: str
    gather: Callable[[dict], dict]
    judge: Callable[..., Awaitable[dict]]


TOOLS: dict[str, Tool] = {}


def tool(name: str, summary: str, gather: Callable[[dict], dict]):
    def register(judge):
        TOOLS[name] = Tool(name, summary, gather, judge)
        return judge

    return register


def require(payload: dict, *keys: str) -> None:
    missing = [key for key in keys if key not in payload]
    if missing:
        raise BadInput(f"input is missing {', '.join(missing)}")


def listed(payload: dict, single: str, plural: str) -> list:
    """The items under `plural` or `single`, as a list: one value given on the command line is a string, two a list."""
    value = payload.get(plural) or payload.get(single)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]
