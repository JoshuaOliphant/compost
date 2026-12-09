#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["typesafe-sdk>=0.7.1"]
# ///
# ABOUTME: Command line for compost's Jev tools: `jev.py <tool> [key=value ...]` takes input and prints a JSON judgment.
# ABOUTME: Exit 0 answered, 2 bad input, 3 Jev unavailable (no key, API failure, or no uv: fall back to your own judgment).
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import needs_uv  # first: re-execs under uv when typesafe-sdk is missing
from jevtools import meta, review, spec, testing  # noqa: F401  (importing registers the tools)
from jevtools.core import TYPESAFE_URL, Cache, Unavailable, base_url, model, open_client, session
from jevtools.registry import TOOLS, BadInput

EXIT_BAD_INPUT = 2
EXIT_UNAVAILABLE = needs_uv.EXIT_UNAVAILABLE


def read_input(source: str | None, fields: list[str] | None = None) -> dict:
    """The tool's input: a JSON file (`--input`), stdin, or `key=value` arguments, which win over either.

    Arguments keep a call free of shell variables, redirects and braces, which permission checks refuse.
    `key=value` sets a string, `key:=value` a JSON value such as a number, and a repeated key builds a list.
    """
    fields = fields or []
    if fields and source is None:
        text = "{}"
    else:
        text = Path(source).read_text() if source and source != "-" else sys.stdin.read()
    try:
        payload = json.loads(text or "{}")
    except json.JSONDecodeError as error:
        raise BadInput(f"input is not JSON: {error}") from error
    if not isinstance(payload, dict):
        raise BadInput("input must be a JSON object")
    given: dict[str, list] = {}
    for field in fields:
        key, value = parse_field(field)
        given.setdefault(key, []).append(value)
    return {**payload, **{key: values[0] if len(values) == 1 else values for key, values in given.items()}}


def parse_field(field: str) -> tuple[str, object]:
    key, equals, value = field.partition("=")
    if not equals or not key.rstrip(":"):
        raise BadInput(f"argument {field!r} is not key=value")
    if not key.endswith(":"):
        return key, value
    try:
        return key[:-1], json.loads(value)
    except json.JSONDecodeError as error:
        raise BadInput(f"argument {field!r}: the value after := is not JSON: {error}") from error


async def run(name: str, payload: dict, client_factory=open_client, cache: Cache | None = None) -> dict:
    selected = TOOLS[name]
    gathered = selected.gather(payload)
    async with session(client_factory, cache) as jev:
        result = await selected.judge(jev, gathered)
    return {"tool": name, **result, "jev": {"input_tokens": jev.input_tokens, "cached": jev.cached}}


def main(argv: list[str] | None = None, client_factory=open_client) -> int:
    parser = argparse.ArgumentParser(prog="jev.py", description="compost's Jev tools")
    parser.add_argument("tool", choices=sorted([*TOOLS, "list", "status"]))
    parser.add_argument(
        "fields", nargs="*", metavar="key=value", help="input fields; key:=value for JSON, a repeated key for a list"
    )
    parser.add_argument("--input", help="JSON file with the tool's input; default stdin, or none when fields are given")
    args = parser.parse_args(argv)
    if args.tool == "list":
        for name, entry in sorted(TOOLS.items()):
            print(f"{name:16} {entry.summary}")
        return 0
    try:
        if args.tool == "status":
            client_factory()  # builds the client without a request, so a key or proxy it can't use shows here
            # A key proves TypeSafe will answer; another server may not be running, and status sends nothing to it.
            state = "ready" if base_url() == TYPESAFE_URL else "configured (not contacted)"
            print(f"jev {state}: {model()} at {base_url()}; {len(TOOLS)} tools available")
            return 0
        result = asyncio.run(run(args.tool, read_input(args.input, args.fields), client_factory))
    except BadInput as error:
        print(f"bad input: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except Unavailable as error:
        # One line, even when the reason quotes a multi-line error page from a proxy.
        reason = " ".join(str(error).split()).rstrip(".")
        print(f"jev unavailable: {reason}. Make this call yourself.", file=sys.stderr)
        return EXIT_UNAVAILABLE
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
