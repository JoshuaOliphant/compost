# ABOUTME: Tells a change to a project's own version or its changelog from any other, by what the file says once its version
# ABOUTME: is left out. A dependency's version, or code in a file named like a changelog, is never one.
from __future__ import annotations

import json
import re
import tempfile
import tomllib
from pathlib import Path, PurePosixPath

from git_notes import git

CHANGELOGS = ("", ".md", ".rst", ".txt")
JSON_MANIFESTS = ("package.json", "package-lock.json", "plugin.json", "manifest.json", "composer.json", "deno.json")
TOML_MANIFESTS = ("pyproject.toml", "Cargo.toml", "uv.lock")
OWN_TABLES = (("project",), ("package",), ("tool", "poetry"), ("workspace", "package"))
IN_THIS_FOLDER = ({"editable": "."}, {"virtual": "."})
VERSION_FILE = re.compile(r"\s*v?\d[\w.+-]*\s*")
PYTHON_VERSION = re.compile(r"""^__version__\s*=\s*["'][^"']*["']\s*$""", re.MULTILINE)


def is_changelog(path: str) -> bool:
    name = PurePosixPath(path)
    return name.stem.upper() == "CHANGELOG" and name.suffix.lower() in CHANGELOGS


def without_version(path: str, content: str) -> str | None:
    """What the file says besides the project's own version, or None for a file that isn't known to hold one."""
    name = PurePosixPath(path).name
    try:
        if name in JSON_MANIFESTS:
            data = json.loads(content)
            holders = [data, data.get("packages", {}).get("")] if name == "package-lock.json" else [data]
        elif name in TOML_MANIFESTS:
            data = tomllib.loads(content)
            holders = own_packages(data) if name == "uv.lock" else [within(data, table) for table in OWN_TABLES]
        elif name.endswith(".py"):
            return PYTHON_VERSION.sub("", content)
        else:
            return "" if name == "VERSION" and VERSION_FILE.fullmatch(content) else None
    except (ValueError, AttributeError):
        return None
    for holder in holders:
        if isinstance(holder, dict) and isinstance(holder.get("version"), str):
            del holder["version"]
    return json.dumps(data, indent=1, sort_keys=True, default=str)


def within(data: object, table: tuple[str, ...]) -> object:
    for key in table:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def own_packages(lock: dict) -> list[dict]:
    return [one for one in lock.get("package", []) if one.get("source") in IN_THIS_FOLDER]


def held(repo: Path, rev: str, path: str) -> str | None:
    shown = git(repo, "show", f"{rev}:{path}")
    return None if shown.returncode else without_version(path, shown.stdout)


def only_version(repo: Path, old: str, new: str, path: str) -> bool:
    """Whether `path` is the changelog, or says the same in both commits but for the project's own version."""
    before, after = held(repo, old, path), held(repo, new, path)
    return is_changelog(path) or (after is not None and before == after)


def settles_only_version(repo: Path, base: str, ours: str, theirs: str, merged: str, path: str) -> bool:
    """Whether `path` as merged is the changelog, or both sides' changes in full but for the project's own version."""
    if is_changelog(path):
        return True
    sides = [held(repo, rev, path) for rev in (ours, base, theirs, merged)]
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder) / str(at) for at in range(3)]
        for file, side in zip(files, sides, strict=False):
            file.write_text(side or "")
        joined = git(repo, "merge-file", "-p", *map(str, files))
    return None not in sides and joined.returncode == 0 and joined.stdout == sides[-1]
