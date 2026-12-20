# ABOUTME: The one door to the decision model for compost's tools (TypeSafe Jev, or an open model a local Ollaya serves): server,
# ABOUTME: model and key lookup, a content-hash cache, bounded concurrency. Tools call Jev.ask and read Answers, or get Unavailable.
import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
import tempfile
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from typesafe_sdk import AsyncTypeSafeClient, Choice, TypeSafeAuthenticationError, TypeSafeError

from jevtools.registry import BadInput

# The SDK's own env vars pick the server and model, so an Ollaya install (a local server with TypeSafe's wire format)
# works the way its docs say: TYPESAFE_BASE_URL=http://localhost:11435, TYPESAFE_DEFAULT_MODEL=<open model>.
# hooks/skill-drift.ts repeats this server, model and key rule in TypeScript; tests/jev-servers.ts holds the cases both meet.
DEFAULT_MODEL = "jev-latest"
MODEL_VAR = "TYPESAFE_DEFAULT_MODEL"
TYPESAFE_URL = "https://api.typesafe.ai"
BASE_URL_VAR = "TYPESAFE_BASE_URL"
# Sent to a server other than TypeSafe instead of a real key; Ollaya accepts any key unless OLLAYA_API_KEY is set.
LOCAL_KEY = "local"
# The key is the plugin's sensitive userConfig option. Claude Code puts it in each hook's environment under
# OPTION_VAR, and scripts/session_env.sh copies it there for the scripts Claude runs. No other place counts as the
# key: the plugin directory refuses a plugin that sends a credential it found on the user's machine.
OPTION = "typesafe_api_key"
OPTION_VAR = f"CLAUDE_PLUGIN_OPTION_{OPTION.upper()}"
IPV4_LOOPBACK = ipaddress.IPv4Network("127.0.0.0/8")
IPV6_LOOPBACK = ipaddress.IPv6Address("::1")
CACHE = Path.home() / ".cache" / "compost" / "jev-cache.json"
# The most options one Choice may carry. typesafe-sdk 0.7.1 does not encode the API's cap, so this is the
# lower of the two values compost has used (250 and 254); see the ruling on issue #105.
CHOICE_LIMIT = 250
# Runners-up a tool reports beside its pick.
ALTERNATIVES = 2


class Unavailable(Exception):
    """Jev cannot answer (no key, or the API failed); callers fall back to their own judgment."""


def model_of(chosen: str | None) -> str:
    return chosen or DEFAULT_MODEL


def url_of(base: str | None) -> str:
    return (base or TYPESAFE_URL).rstrip("/")


def model() -> str:
    return model_of(os.environ.get(MODEL_VAR))


def base_url() -> str:
    return url_of(os.environ.get(BASE_URL_VAR))


def carries_key(url: str) -> bool:
    """Whether the option's key may go to `url`: over HTTPS, or to this machine. Plain HTTP elsewhere would expose it."""
    # A URL this can't read gets the placeholder, as the hook's URL parser refuses it. Before 3.11.4, urlsplit
    # passes a bracketed host it can't read on to is_this_machine.
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" or parsed.hostname == "localhost" or is_this_machine(parsed.hostname or "")
    except ValueError:
        return False


def is_this_machine(host: str) -> bool:
    """Whether `host` is ::1 or in 127.0.0.0/8, read as a URL parser reads it: the hook only sees Node's normalised
    host, where 127.1, 0x7f.1 and 2130706433 are 127.0.0.1. An IPv4-mapped or zoned address is not this machine on
    either side. A host with a colon that is no IPv6 address raises ValueError.
    """
    if ":" in host:
        return ipaddress.IPv6Address(host) == IPV6_LOOPBACK
    # inet_aton reads the short, hex and octal forms URL parsers accept; glibc's also stops at a space, so only
    # characters an IPv4 host can hold reach it. A URL parser drops one trailing dot from an IPv4 host.
    number = host.removesuffix(".")
    if not re.fullmatch(r"[0-9a-fx.]+", number):
        return False
    try:
        return ipaddress.IPv4Address(socket.inet_aton(number)) in IPV4_LOOPBACK
    except OSError:
        return False


def refused_placeholder(error: Exception) -> str:
    """Why a 401 came back from a server that was sent the placeholder because it is plain HTTP and not this machine."""
    url = base_url()
    if not isinstance(error, TypeSafeAuthenticationError) or url == TYPESAFE_URL or carries_key(url):
        return ""
    return (
        f"; {url} wants a key, and compost sends the {OPTION} option only over HTTPS or to this machine, "
        "so put the server behind HTTPS or tunnel it to localhost"
    )


@dataclass(frozen=True)
class Server:
    """Where a Jev request goes, the model it names, and the key it carries."""

    url: str
    model: str
    key: str


def server_for(base: str | None, chosen: str | None, key: str | None) -> Server | None:
    """The server the SDK variables `base` and `chosen` name, with the option's `key` or the placeholder.

    None is TypeSafe without a key, which would refuse the request. serverFor in hooks/skill-drift.ts decides the same.
    """
    url, model = url_of(base), model_of(chosen)
    if url == TYPESAFE_URL:
        return Server(url, model, key) if key else None
    return Server(url, model, key if key and carries_key(url) else LOCAL_KEY)


def configured_server() -> Server | None:
    return server_for(os.environ.get(BASE_URL_VAR), os.environ.get(MODEL_VAR), os.environ.get(OPTION_VAR))


def cache_key(tool: str, state: dict, questions: dict) -> str:
    described = {name: question.model_dump(mode="json") for name, question in questions.items()}
    # TypeSafe's URL stays out of the key, so caches written before other servers were possible still hit.
    server = [] if base_url() == TYPESAFE_URL else [base_url()]
    payload = json.dumps([model(), tool, state, described, *server], sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


class Cache:
    def __init__(self, path: Path | None = None):
        self.path = path or CACHE
        try:
            self.entries: dict[str, dict] = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            self.entries = {}

    def get(self, key: str) -> dict | None:
        return self.entries.get(key)

    def put(self, key: str, answers: dict) -> None:
        self.entries[key] = answers

    def save(self) -> None:
        """Writes a temp file and renames it, since the Stop hook saves from parallel sessions."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=self.path.parent, delete=False, suffix=".tmp") as handle:
            handle.write(json.dumps(self.entries))
        os.replace(handle.name, self.path)


class Answers:
    """Jev's answers to one ask, read by question name. The SDK's answer dicts stay behind this view and in the cache."""

    def __init__(self, raw: dict[str, dict]):
        self.raw = raw

    def noul(self, name: str) -> float:
        return self.raw[name]["noul"]

    def score(self, name: str) -> float:
        return self.raw[name]["score"]

    def confidence(self, name: str) -> float:
        return self.raw[name]["confidence"]

    def choice(self, name: str) -> str:
        """The option a Choice picked."""
        return self.raw[name]["choice"]

    def probabilities(self, name: str) -> dict[str, float]:
        """A Choice's or Score's probability per option, in the order the question listed them."""
        return self.raw[name]["probabilities"]

    def ranked(self, name: str, count: int | None = None) -> list[tuple[str, float]]:
        """A Choice's or Score's options, likeliest first; ties keep the order the question listed them in."""
        return sorted(self.probabilities(name).items(), key=lambda item: -item[1])[:count]


class Jev:
    def __init__(self, client, cache: Cache, concurrency: int = 8):
        self.client = client
        self.cache = cache
        self.semaphore = asyncio.Semaphore(concurrency)
        self.input_tokens = 0
        self.cached = 0

    async def ask(self, tool: str, state: dict, questions: dict) -> Answers:
        key = cache_key(tool, state, questions)
        if (hit := self.cache.get(key)) is not None and questions.keys() <= hit.keys():
            self.cached += 1
            return Answers(hit)
        async with self.semaphore:
            try:
                response = await self.client.system_one(state=state, questions=questions, model=model())
            except (TypeSafeError, OSError) as error:
                raise Unavailable(f"Jev request failed: {error}{refused_placeholder(error)}") from error
        answers = {name: answer.model_dump(mode="json") for name, answer in response.answers.items()}
        self.input_tokens += response.usage.input_tokens
        missing = [name for name in questions if name not in answers]
        if missing:
            raise Unavailable(f"Jev returned no answer for {', '.join(missing)}")
        self.cache.put(key, answers)
        return Answers(answers)


MISSING_KEY = (
    f"no TypeSafe key is set; get one at https://docs.typesafe.ai and enter it with /plugin configure compost "
    f"(the {OPTION} option); or run Ollaya locally and set {BASE_URL_VAR} and {MODEL_VAR}, which needs a key only "
    "if it sets OLLAYA_API_KEY (compost's README, Jev tools)"
)


def open_client() -> AsyncTypeSafeClient:
    server = configured_server()
    if server is None:
        raise Unavailable(MISSING_KEY)
    try:
        return AsyncTypeSafeClient(api_key=server.key, base_url=server.url, model=server.model)
    except (TypeSafeError, ValueError, ImportError) as error:
        # A malformed key, or a proxy setting the HTTP client cannot use (unknown scheme, SOCKS without socksio).
        raise Unavailable(f"TypeSafe client could not start: {error}") from error


@asynccontextmanager
async def session(client_factory=open_client, cache: Cache | None = None, concurrency: int = 8) -> AsyncGenerator[Jev]:
    cache = cache or Cache()
    async with client_factory() as client:
        yield Jev(client, cache, concurrency)
    cache.save()


def parts(options: list[str]) -> list[list[str]]:
    """`options` in runs of at most CHOICE_LIMIT, in order."""
    return [options[index : index + CHOICE_LIMIT] for index in range(0, len(options), CHOICE_LIMIT)]


async def narrow(
    jev,
    tool: str,
    state: dict,
    groups: dict[str, list[str]],
    question: Callable[[dict[str, list[str]]], Choice],
    keep: int = 1,
    also: dict | None = None,
) -> tuple[list[str], Answers | None]:
    """Choose among more options than one Choice can carry, in two stages.

    When every option fits under CHOICE_LIMIT, returns them all and asks nothing. Otherwise asks
    `question(groups)` as "group" (with any `also` questions) and returns the options of the `keep`
    likeliest groups that fit under the cap together, with the answers. A group past the cap is split
    into parts first, so every option stays reachable; options two stages cannot reach are a BadInput.
    """
    options = [option for members in groups.values() for option in members]
    if len(options) <= CHOICE_LIMIT:
        return options, None
    split: dict[str, list[str]] = {}
    for label, members in groups.items():
        pieces = parts(members)
        if len(pieces) == 1:
            split[label] = members
        else:
            split.update({f"{label} (part {i} of {len(pieces)})": piece for i, piece in enumerate(pieces, 1)})
    if len(split) > CHOICE_LIMIT:
        raise BadInput(
            f"{len(options)} options in {len(split)} groups; at most {CHOICE_LIMIT} groups of {CHOICE_LIMIT} "
            "can be chosen among, so narrow the input"
        )
    answers = await jev.ask(tool, state, {"group": question(split), **(also or {})})
    kept: list[str] = []
    for label, _ in answers.ranked("group", keep):
        if kept and len(kept) + len(split[label]) > CHOICE_LIMIT:
            continue
        kept += split[label]
    return kept, answers
