# ABOUTME: Reads this machine's Claude Code config: plugins and marketplace catalogs via the `claude` CLI, personal
# ABOUTME: skills, settings.json.
# ABOUTME: Owns the policy for whether a plugin or skill is active here, shared by skill_drift and `pile.py replaced`.
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

MANIFEST = Path(".claude-plugin", "plugin.json")
CLAUDE_DIR = Path.home() / ".claude"
UNINSTALLABLE_SCOPES = frozenset({"user", "project", "local"})


class ClaudeConfigError(Exception):
    pass


def config_dir(environ: Mapping[str, str] = os.environ) -> Path:
    return Path(environ.get("CLAUDE_CONFIG_DIR") or CLAUDE_DIR)


def session_transcript(session: str, config: Path) -> Path | None:
    """Where Claude Code keeps one session's transcript, or None for a session that keeps none on this disk."""
    return next(config.glob(f"projects/*/{session}.jsonl"), None) if session else None


def claude(*args: str, claude_dir: Path | None = None) -> str:
    """Runs the CLI against `claude_dir` through CLAUDE_CONFIG_DIR when it is not the default ~/.claude."""
    env = None
    if claude_dir is not None and claude_dir != CLAUDE_DIR:
        env = os.environ | {"CLAUDE_CONFIG_DIR": str(claude_dir)}
    try:
        result = subprocess.run(["claude", *args], capture_output=True, text=True, check=False, env=env)
    except FileNotFoundError as error:
        raise ClaudeConfigError("the claude CLI is not on PATH") from error
    if result.returncode != 0:
        raise ClaudeConfigError(f"claude {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def _claude_json(*args: str, claude_dir: Path | None) -> list[dict]:
    output = claude(*args, "--json", claude_dir=claude_dir)
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        raise ClaudeConfigError(f"claude {' '.join(args)} --json printed no JSON: {error}") from error


def installed_plugins(claude_dir: Path | None = None) -> list[dict]:
    return _claude_json("plugin", "list", claude_dir=claude_dir)


def marketplace_listings(claude_dir: Path | None = None) -> dict[str, frozenset[str]]:
    """Each configured marketplace, mapped to the plugin names its local clone's catalog lists. A marketplace with
    no clone yet, no catalog, or a malformed one is left out, with a warning on stderr for a malformed one: nothing
    can be said about what it lists."""
    listings = {}
    for marketplace in _claude_json("plugin", "marketplace", "list", claude_dir=claude_dir):
        name, location = marketplace.get("name"), marketplace.get("installLocation")
        if not (name and location):
            continue
        catalog = Path(location) / ".claude-plugin" / "marketplace.json"
        if not catalog.is_file():
            continue
        try:
            listings[name] = catalog_names(catalog)
        except ClaudeConfigError as error:
            print(f"warning: {error}; its installs are not checked", file=sys.stderr)
    return listings


def catalog_names(catalog: Path) -> frozenset[str]:
    """The plugin names a marketplace's own `marketplace.json` lists; it is the marketplace's content, so a catalog
    that is unreadable or not shaped as `{"plugins": [{"name": ...}]}` raises rather than being trusted."""
    try:
        data = json.loads(catalog.read_text())
    except (OSError, ValueError) as error:
        raise ClaudeConfigError(f"cannot read {catalog}: {error}") from error
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list) or not all(
        isinstance(plugin, dict) and isinstance(plugin.get("name"), str) for plugin in plugins
    ):
        raise ClaudeConfigError(f"{catalog} does not list plugins by name")
    return frozenset(plugin["name"] for plugin in plugins)


def personal_skills(claude_dir: Path) -> set[str]:
    skills = claude_dir / "skills"
    return {entry.name for entry in skills.iterdir()} if skills.is_dir() else set()


def read_settings(claude_dir: Path) -> dict:
    return read_settings_file(claude_dir / "settings.json")


def read_settings_file(path: Path) -> dict:
    """One settings file's content, {} when there is none. A file Claude Code couldn't read either is an error, so
    nothing is ever written over it."""
    try:
        settings = json.loads(path.read_text()) if path.exists() else {}
    except ValueError as error:
        raise ClaudeConfigError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(settings, dict):
        raise ClaudeConfigError(f"{path} does not hold a JSON object")
    return settings


def write_settings_file(path: Path, settings: dict) -> None:
    """Replaces the file whole, so a session reading it never sees half of one. A symlink keeps pointing where it did."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False, suffix=".tmp") as handle:
        handle.write(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    if target.exists():
        shutil.copymode(target, handle.name)
    else:
        os.chmod(handle.name, 0o644)  # a temporary file is private to its owner, and this one may be committed
    os.replace(handle.name, target)


def turn_off_skills(claude_dir: Path, names: list[str]) -> None:
    settings = read_settings(claude_dir)
    overrides = settings.setdefault("skillOverrides", {})
    for name in names:
        overrides[name] = "off"
    write_settings_file(claude_dir / "settings.json", settings)


def plugin_name(plugin_id: str) -> str:
    """The `plugin` in a `plugin@marketplace` id."""
    return plugin_id.partition("@")[0]


def _runs_from(plugin: dict, root: Path) -> bool:
    # The fallback relies on the CLI caching installs as `cache/<marketplace>/<plugin>/<version>`; if that layout
    # changes it stops matching, and other_installs then reports nothing rather than the wrong copy.
    path = Path(plugin["installPath"]).resolve()
    return path == root or (path.parent == root.parent and root.parent.name == plugin_name(plugin["id"]))


@dataclass
class Config:
    """Enabled plugins come from `claude plugin list --json`, run only when a plugin or plugin skill is asked about:
    the CLI merges every settings scope and the plugins synced from claude.ai, which `enabledPlugins` in
    settings.json alone does not. Skills are switched off only by `skillOverrides` in settings.json."""

    personal: frozenset[str]
    overrides: dict[str, str]
    list_plugins: Callable[[], list[dict]]
    list_marketplaces: Callable[[], dict[str, frozenset[str]]] = dict

    @cached_property
    def _listing(self) -> list[dict]:
        return self.list_plugins()

    @cached_property
    def enabled(self) -> frozenset[str]:
        return frozenset(plugin["id"] for plugin in self._listing if plugin.get("enabled"))

    @cached_property
    def synced(self) -> frozenset[str]:
        """Enabled ids only claude.ai can turn off: synced, with no enabled install at a local scope."""
        scopes: dict[str, set] = {}
        for plugin in self._listing:
            if plugin.get("enabled"):
                scopes.setdefault(plugin["id"], set()).add(plugin.get("scope"))
        return frozenset(plugin_id for plugin_id, found in scopes.items() if found == {"synced"})

    @cached_property
    def orphaned(self) -> list[tuple[str, str]]:
        """Installs, enabled or not, as `(plugin@marketplace, scope)`, that their marketplace's clone no longer lists.
        Installs from a marketplace with no clone (claude.ai's synced plugins, a removed marketplace) prove nothing,
        and a scope the CLI cannot uninstall from is not offered."""
        listings = self.list_marketplaces()
        orphans = []
        for plugin in self._listing:
            name, _, marketplace = plugin["id"].partition("@")
            scope = plugin.get("scope")
            if marketplace in listings and name not in listings[marketplace] and scope in UNINSTALLABLE_SCOPES:
                orphans.append((plugin["id"], scope))
        return orphans

    def other_installs(self, root: Path) -> list[str]:
        """Enabled ids for the plugin running from `root`, other than its own: the same plugin reached through a
        second marketplace, which loads every skill twice. The running id is the enabled install at `root`, or, after
        an update the session has not restarted for, the one whose versioned cache directory is beside it
        (`cache/<marketplace>/<plugin>/<version>`). Nothing is returned when no enabled install runs from `root`
        (a --plugin-dir checkout, or a copy already disabled), or when the running install is orphaned: its
        marketplace dropped it, so the other id is the one to keep."""
        root = root.resolve()
        here = {
            plugin["id"]
            for plugin in self._listing
            if plugin.get("enabled") and plugin.get("installPath") and _runs_from(plugin, root)
        }
        if here & {plugin_id for plugin_id, _ in self.orphaned}:
            return []
        names = {plugin_name(plugin_id) for plugin_id in here}
        return sorted(
            plugin_id for plugin_id in self.enabled if plugin_name(plugin_id) in names and plugin_id not in here
        )

    def plugin_enabled(self, plugin_id: str) -> bool:
        """`plugin_id` is `plugin@marketplace`."""
        return plugin_id in self.enabled

    def is_synced(self, plugin_id: str) -> bool:
        return plugin_id in self.synced

    def skill_active(self, name: str) -> bool:
        """`name` is a plugin's skill (`plugin:skill`), active under any marketplace's `plugin`, or a personal skill."""
        if self.overrides.get(name) == "off":
            return False
        if ":" not in name:
            return name in self.personal
        plugin = name.split(":", 1)[0]
        return any(plugin_name(plugin_id) == plugin for plugin_id in self.enabled)

    def skill_gone(self, name: str) -> bool:
        """Whether an enabled plugin no longer ships `plugin:skill`, as after an update that dropped it. An install
        whose folder can't be read says nothing, so one of those among the plugin's installs makes this False."""
        if ":" not in name:
            return False
        plugin, skill = name.split(":", 1)
        roots = [root for root, _ in self._installs(plugin)]
        read = all(root.is_absolute() and root.is_dir() for root in roots)
        return bool(roots) and read and not any(shipped(root, skill) for root in roots)

    def shipping_versions(self, name: str) -> list[tuple[int, ...]]:
        """The version of each enabled install that ships `plugin:skill`, or that can't be read to tell."""
        if ":" not in name:
            return []
        plugin, skill = name.split(":", 1)
        return [
            release(version)
            for root, version in self._installs(plugin)
            if not (root.is_absolute() and root.is_dir()) or shipped(root, skill)
        ]

    def _installs(self, plugin: str) -> list[tuple[Path, str]]:
        """The folder and version of each enabled install of `plugin`."""
        return [
            (Path(install.get("installPath") or ""), str(install.get("version")))
            for install in self._listing
            if install.get("enabled") and plugin_name(install["id"]) == plugin
        ]


def release(version: object) -> tuple[int, ...]:
    """`1.10.2` as numbers that compare in order, or () for what has no order, such as a commit."""
    if not re.fullmatch(r"\d+(\.\d+)+", str(version)):
        return ()
    numbers = [int(number) for number in str(version).split(".")]
    return tuple(numbers + [0] * (3 - len(numbers)))


def shipped(root: Path, skill: str) -> Path | None:
    """The page of `skill` in the plugin at `root`, wherever its manifest puts skills and commands. A skill goes by its
    folder's name or its own; a command in a folder by `folder:name`. A command the manifest spells out has the
    manifest for its page. A plugin that is one skill at its root has whatever it is asked about, since nothing there
    gives the skill's name for sure."""
    name = skill.split(":")[-1]
    pages = sorted(root.rglob("SKILL.md"))
    found = [page for page in pages if page.parent.name == name]
    found += [page for page in pages if own_name(page) == name]
    command = [page for page in [command_page(root, skill)] if page]
    found = command + found if ":" in skill else found + command
    return next(iter(found + [page for page in pages if page.parent == root]), None)


def command_page(root: Path, command: str) -> Path | None:
    """The page of `command` in the plugin at `root`. A manifest can spell commands out by name, or list the files and
    folders they are in, where every page is a command. Otherwise
    `folder:name` is a `name.md` in `folder`, and a bare `name` may be in any folder. The manifest and the marketplace's
    entry can both put commands anywhere, so outside `commands` a page counts when it has frontmatter, as a command
    does and a page of docs does not. Calling a command gone that isn't loses its hits, so a doubt counts as shipped."""
    named = manifest(root).get("commands")
    if isinstance(named, dict) and command in named:
        source = named[command].get("source") if isinstance(named[command], dict) else None
        inside = isinstance(source, str) and source and (root / source).resolve().is_relative_to(root.resolve())
        return root / (source if inside else MANIFEST)
    listed = [named] if isinstance(named, str) else named if isinstance(named, list) else []
    places = {root / place for place in listed if isinstance(place, str)}
    parts = command.split(":")
    wanted = (*parts[:-1], f"{parts[-1]}.md")
    skills = {page.parent for page in root.rglob("SKILL.md")} - {root}
    for page in sorted(root.rglob(wanted[-1]), key=lambda page: (not places & {page, *page.parents}, page)):
        inside = page.relative_to(root).parts
        if inside[-len(wanted) :] != wanted:
            continue
        if places & {page, *page.parents}:
            return page
        if inside[0] == "agents" or skills & set(page.parents):
            continue
        if "commands" in inside or frontmatter(page.read_text(errors="replace")):
            return page
    return None


def manifest(root: Path) -> dict:
    """What the plugin at `root` says about itself, or {} when nothing there can be read."""
    try:
        data = json.loads((root / MANIFEST).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def own_name(page: Path) -> str | None:
    """The `name` in a skill's frontmatter."""
    name = re.search(r"^name:(.*)$", frontmatter(page.read_text(errors="replace")), re.MULTILINE)
    return name[1].strip().strip("\"'") if name else None


def frontmatter(text: str) -> str:
    """The YAML block between a file's opening `---` and the next one, or "" without one."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\s*$", text, re.DOTALL | re.MULTILINE)
    return match.group(1) if match else ""


def read(claude_dir: Path) -> Config:
    return Config(
        personal=frozenset(personal_skills(claude_dir)),
        overrides=read_settings(claude_dir).get("skillOverrides", {}),
        list_plugins=lambda: installed_plugins(claude_dir),
        list_marketplaces=lambda: marketplace_listings(claude_dir),
    )
