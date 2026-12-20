# ABOUTME: The "Jev unavailable" contract every Jev script shares: the Unavailable error, exit code 3, and its one line.
# ABOUTME: Imports nothing from typesafe-sdk, so needs_uv can report a missing SDK through it.
import sys

# Skills read exit 3 from any Jev script as "make this call yourself".
EXIT = 3


class Unavailable(Exception):
    """Jev cannot answer (no key, a client that cannot start, or the API failed); callers fall back to their own
    judgment."""


def report(reason: object) -> int:
    """Prints why Jev is unavailable as one line on stderr, even when the reason quotes a multi-line error page from a
    proxy, and returns EXIT."""
    text = " ".join(str(reason).split()).rstrip(".")
    print(f"jev unavailable: {text}. Make this call yourself.", file=sys.stderr)
    return EXIT
