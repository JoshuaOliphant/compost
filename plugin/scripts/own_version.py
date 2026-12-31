# ABOUTME: Tells a change to a project's own version or its changelog from any other, by what the file says once its version
# ABOUTME: is left out. A dependency's version, or code in a file named like a changelog, is never one.
from __future__ import annotations

import ast
import json
import re
import subprocess
import tempfile
import tomllib
import warnings
from pathlib import Path, PurePosixPath

from git_notes import git

CHANGELOGS = (".md", ".rst", ".txt")
JSON_MANIFESTS = ("package.json", "package-lock.json", "plugin.json", "manifest.json", "composer.json", "deno.json")
TOML_MANIFESTS = ("pyproject.toml", "Cargo.toml", "uv.lock", "Cargo.lock")
OWN_TABLES = (("project",), ("package",), ("tool", "poetry"), ("workspace", "package"))
OWN_SOURCES = {"uv.lock": ({"editable": "."}, {"virtual": "."}), "Cargo.lock": (None,)}
PLAIN_FILE, PROGRAM = "100644", "100755"
VERSION_FILE = re.compile(r"\s*v?\d[\w.+!-]*\s*")


def is_changelog(path: str) -> bool:
    """Whether `path` is named as a changelog is. Without an extension only CHANGELOG is, since a script may be called
    `changelog`."""
    name = PurePosixPath(path)
    return name.name == "CHANGELOG" or (name.stem.upper() == "CHANGELOG" and name.suffix.lower() in CHANGELOGS)


def without_version(path: str, content: str) -> str | None:
    """What the file says besides the project's own version, or None for a file that isn't known to hold one."""
    name = PurePosixPath(path).name
    try:
        if name in JSON_MANIFESTS:
            data = json.loads(content)
            holders = [data, data.get("packages", {}).get("")] if name == "package-lock.json" else [data]
        elif name in TOML_MANIFESTS:
            data = tomllib.loads(content)
            own = OWN_SOURCES.get(name)
            holders = [one for one in data.get("package", []) if one.get("source") in own] if own else tables(data)
        elif name.endswith(".py"):
            return without_python_version(content)
        else:
            return "" if name == "VERSION" and VERSION_FILE.fullmatch(content) else None
    except (ValueError, AttributeError, SyntaxError, RecursionError, MemoryError):
        return None
    for holder in holders:
        if not isinstance(holder, dict):
            continue
        version = holder.get("version")
        if isinstance(version, str) and VERSION_FILE.fullmatch(version):
            del holder["version"]
    # A date in TOML, marked with a character no file can hold, so that it never equals a string that reads like it.
    return json.dumps(data, indent=1, default="\udcff{}".format)


def without_python_version(content: str) -> str:
    """`content` with what the module sets `__version__` to left out. Read as Python, since a line inside a longer text
    can look the same."""
    lines = content.encode().splitlines(keepends=True)
    with warnings.catch_warnings(action="ignore"):
        module = ast.parse(content)
    for statement in module.body:
        match statement:
            case ast.Assign([ast.Name("__version__")], ast.Constant(str(version)) as value):
                if VERSION_FILE.fullmatch(version) and value.lineno == value.end_lineno:
                    line = lines[value.lineno - 1]
                    lines[value.lineno - 1] = line[: value.col_offset] + line[value.end_col_offset :]
    return b"".join(lines).decode()


def within(data: object, table: tuple[str, ...]) -> object:
    for key in table:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def tables(data: dict) -> list[object]:
    return [within(data, table) for table in OWN_TABLES]


def mode(repo: Path, rev: str, path: str) -> str:
    """How git keeps `path` in `rev`, such as 100755 for a program, or "" when it isn't there."""
    return git(repo, "ls-tree", "--full-tree", rev, "--", path).stdout.partition(" ")[0]


def same_kind_of_file(repo: Path, revs: tuple[str, ...], path: str) -> bool:
    """Whether `path` is the same kind of file in each of `revs`, and never a link, which holds the name of another."""
    return {mode(repo, rev, path) for rev in revs} in ({PLAIN_FILE}, {PROGRAM})


def git_bytes(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Bytes, since a change of line endings or in a file that isn't UTF-8 is a change too."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


def held(repo: Path, rev: str, path: str) -> str | None:
    shown = git_bytes(repo, "show", f"{rev}:{path}")
    try:
        return None if shown.returncode else without_version(path, shown.stdout.decode())
    except UnicodeDecodeError:
        return None


def only_version(repo: Path, old: str, new: str, path: str) -> bool:
    """Whether `path` is the changelog, or says the same in both commits but for the project's own version."""
    if is_changelog(path):
        return mode(repo, new, path) == PLAIN_FILE
    before, after = held(repo, old, path), held(repo, new, path)
    return after is not None and before == after and same_kind_of_file(repo, (old, new), path)


def settles_only_version(repo: Path, base: str, ours: str, theirs: str, merged: str, path: str) -> bool:
    """Whether `path` as merged is the changelog, or both sides' changes in full but for the project's own version."""
    revs = (ours, base, theirs, merged)
    if is_changelog(path):
        return mode(repo, merged, path) == PLAIN_FILE
    sides = [held(repo, rev, path) for rev in revs]
    if None in sides or not same_kind_of_file(repo, revs, path):
        return False
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder) / str(at) for at in range(3)]
        for file, side in zip(files, sides, strict=False):
            file.write_bytes((side or "").encode())
        joined = git_bytes(repo, "merge-file", "-p", *map(str, files))
    return joined.returncode == 0 and joined.stdout.decode() == sides[-1]
