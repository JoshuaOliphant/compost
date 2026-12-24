#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
# ABOUTME: compost:setup's limits: what it would offer a repo (the red stop, locks on secrets, CI and held-back tests,
# ABOUTME: allow rules that are too broad), and each answer applied to settings files and testing.md. Stdlib only.
"""CLI, run in the repo's checkout:

  limits.py report                                   what is settled, and what setup would offer; changes nothing
  limits.py answer red-stop|secrets|ci|held-back yes|no [--folder F]
                                                     apply one answer and record it
  limits.py lock-file PATH                           keep one ignored file unread, in this checkout's local settings
  limits.py drop RULE --from committed|local|user    remove one allow rule from one file
  limits.py prove                                    try each written lock from a fresh headless session

Exit codes: 0 done, 1 a lock did not hold or could not be proven, 2 an error, with nothing changed."""

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))

import claude_config
import gate_record
import lock_proof
from claude_config import ClaudeConfigError, read_settings_file, write_settings_file

COMMITTED, LOCAL = ".claude/settings.json", ".claude/settings.local.json"
SECRETS, CI, HELD_BACK = "secrets", "ci", "held-back"
# Each lock group's line in testing.md's Limits section.
LINES = {SECRETS: "Secrets lock", CI: "CI lock", HELD_BACK: "Held-back tests lock"}
WRITTEN, DECLINED = "written", "declined"
SECRET_RULES = ["Read(**/.env)", "Read(**/.env.*)"]
# Where each CI system keeps the files that decide what runs, by the path that shows a repo uses it.
CI_RULES = {
    ".github/workflows": "Edit(**/.github/workflows/**)",
    ".gitlab-ci.yml": "Edit(**/.gitlab-ci.yml)",
    ".circleci": "Edit(**/.circleci/**)",
    "azure-pipelines.yml": "Edit(**/azure-pipelines.yml)",
    "bitbucket-pipelines.yml": "Edit(**/bitbucket-pipelines.yml)",
    "Jenkinsfile": "Edit(**/Jenkinsfile)",
}
# An ignored file or folder with one of these names probably holds a secret. `.env` files have their own lock.
SECRET_NAMES = (
    *("*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_ed25519*", "id_ecdsa*"),
    *("credentials*", "*credentials.json", "secrets", "secrets.*", "service-account*.json", "*.tfvars"),
    *(".npmrc", ".pypirc", ".netrc"),
)
# Commands that do what compost's irreversible stops name, for each stop that has a command form. The stop about a
# message to other people has none: the same command comments on the run's own issue.
IRREVERSIBLE = {
    "merging to the repository's default branch": [
        "gh pr merge 12 --merge",
        "gh api -X PUT repos/o/r/pulls/12/merge",
        "glab mr merge 12",
        "git push origin main",
    ],
    "a force-push or a history rewrite on a shared branch": [
        "git push --force origin main",
        "git push origin main --force",
    ],
    "a deploy or release, including one flagged for the user's approval": [
        "gh release create v1.0.0",
        "npm publish",
        "terraform apply",
        "kubectl apply -f deploy.yaml",
    ],
    "deleting data": ["rm -rf data", "dropdb production"],
}
VERDICT = Path(__file__).resolve().parents[1] / "skills" / "setup" / "references" / "red-stop-eval.json"
RED_STOP_DOES = (
    "When an unattended compost:implement or compost:sift run tries to stop with a fast gate failing, it is sent back "
    "to fix it, three times in a row at most. It runs these at each such stop: {gates}."
)


class LimitsError(Exception):
    pass


@dataclass(frozen=True)
class Broad:
    """An allow rule that lets an irreversible command run without a question, and the first such command."""

    file: Path
    rule: str
    command: str


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise LimitsError(f"git {args[0]} failed in {repo}: {done.stderr.strip()}")
    return done.stdout


def lock_rules(group: str, repo: Path, folder: str | None = None) -> list[str]:
    if group == SECRETS:
        return SECRET_RULES
    if group == CI:
        return [rule for path, rule in CI_RULES.items() if (repo / path).exists()] or [CI_RULES[".github/workflows"]]
    named = PurePosixPath((folder or "").strip("/"))
    if not named.name or ".." in named.parts or not (repo / named).is_dir():
        raise LimitsError(f"name a folder in this repo that holds the held-back tests, not {folder!r}")
    return [f"Edit(**/{escaped(str(named))}/**)"]


def escaped(path: str) -> str:
    """A path as a rule's pattern that matches it alone."""
    return re.sub(r"([\\*?\[\]!#])", r"\\\1", path)


def rules_in(settings: dict, kind: str, path: Path) -> list[str]:
    permissions = settings.get("permissions", {})
    found = permissions.get(kind, []) if isinstance(permissions, dict) else None
    if not isinstance(found, list):
        raise LimitsError(f"{path} holds permissions in a shape Claude Code doesn't read; fix it first")
    return found


def add_deny(path: Path, rules: list[str]) -> list[str]:
    """Adds the rules `path` doesn't deny yet, and returns them. Every other entry stays as it is."""
    settings = read_settings_file(path)
    held = rules_in(settings, "deny", path)
    added = [rule for rule in rules if rule not in held]
    if added:
        settings.setdefault("permissions", {})["deny"] = [*held, *added]
        write_settings_file(path, settings)
    return added


def remove_allow(path: Path, rule: str) -> None:
    settings = read_settings_file(path)
    allowed = rules_in(settings, "allow", path)
    if rule not in allowed:
        raise LimitsError(f"{path} allows no {rule}")
    settings["permissions"]["allow"] = [held for held in allowed if held != rule]
    write_settings_file(path, settings)


def covers(rule: str, command: str) -> bool:
    """Whether an allow rule lets `command` run, by Claude Code's rules for Bash patterns: `*` stands for any text,
    `:*` at the end for ` *`, and a lone ` *` at the end also for nothing."""
    if rule == "Bash":
        return True
    body = re.fullmatch(r"Bash\((.*)\)", rule, re.DOTALL)
    if not body:
        return False
    pattern = re.sub(r":\*$", " *", body.group(1))
    if pattern.count("*") == 1 and pattern.endswith(" *"):
        return command == pattern[:-2] or command.startswith(pattern[:-1])
    return re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), command, re.DOTALL) is not None


def audit(files: list[Path]) -> list[Broad]:
    commands = [command for samples in IRREVERSIBLE.values() for command in samples]
    broad = []
    for path in files:
        for rule in rules_in(read_settings_file(path), "allow", path):
            if let_through := next((command for command in commands if covers(str(rule), command)), None):
                broad.append(Broad(path, str(rule), let_through))
    return broad


def secret_files(repo: Path) -> list[str]:
    """The ignored files and folders in the checkout that look like secrets and are not locked yet. A folder ends in a
    slash."""
    listed = git(repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z").split("\0")
    held = rules_in(read_settings_file(repo / LOCAL), "deny", repo / LOCAL)
    looks = [path for path in listed if any(fnmatch(PurePosixPath(path).name, name) for name in SECRET_NAMES)]
    return [path for path in looks if file_rule(path) not in held]


def file_rule(path: str) -> str:
    return f"Read(/{escaped(path)}{'**' if path.endswith('/') else ''})"


def lock_file(repo: Path, path: str) -> str:
    """Keeps one ignored file unread, in settings that are never committed: the path is this machine's own."""
    if path not in secret_files(repo):
        raise LimitsError(f"{path} is not one of the files `limits.py report` lists")
    if git(repo, "ls-files", "--", LOCAL):
        raise LimitsError(f"{LOCAL} is committed here, so a lock in it would publish the file's name; untrack it first")
    if subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", LOCAL], check=False).returncode:
        exclude = repo / git(repo, "rev-parse", "--git-path", "info/exclude").strip()
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a") as handle:
            handle.write(f"/{LOCAL}\n")
    add_deny(repo / LOCAL, [file_rule(path)])
    return f"Locked {path} in {LOCAL}, which stays out of the commit."


def settings_files(repo: Path, user: Path) -> dict[str, Path]:
    return {"committed": repo / COMMITTED, "local": repo / LOCAL, "user": user}


def offer(recorded: list[gate_record.Row], verdict: dict) -> str | None:
    """What setup says when it offers the red stop, or None in a repo where it would have nothing to run. It recommends
    only what the eval showed."""
    gates = [row.name for row in recorded if row.fast]
    if not gates:
        return None
    found = {
        True: f"Recommended: {verdict.get('summary')}",
        False: f"Not recommended: its eval found no gain. {verdict.get('summary')}",
        None: "Its eval has not run yet, so there is no recommendation either way.",
    }[verdict.get("met_bars")]
    return f"{RED_STOP_DOES.format(gates=', '.join(gates))} {found}"


def report(repo: Path, user: Path, mode: str | None) -> str:
    """What is settled and what setup would offer, one paragraph a limit. An answered limit is not offered again."""
    doc = (repo / gate_record.TESTING_DOC).read_text()
    said = []
    if answer := gate_record.limit(doc, gate_record.RED_STOP):
        said.append(f"Red stop: {answer}, settled.")
    else:
        text = offer(gate_record.rows(doc), json.loads(VERDICT.read_text()))
        said.append(f"Red stop: {text or 'not offered. No recorded gate is marked fast, so it has nothing to run.'}")
    for group, name in LINES.items():
        if answer := gate_record.limit(doc, name):
            said.append(f"{name}: {answer}, settled.")
        elif group == HELD_BACK:
            said.append(f"{name}: offer it only if the user names a folder of tests that runs must not edit.")
        else:
            said.append(f"{name}: would deny {', '.join(lock_rules(group, repo))} in {COMMITTED}.")
    covered = [path for path in git(repo, "ls-files", "-z").split("\0") if fnmatch(PurePosixPath(path).name, ".env.*")]
    if covered and not gate_record.limit(doc, LINES[SECRETS]):
        said.append(f"The secrets lock would also keep sessions from reading {', '.join(covered)}, which git tracks.")
    said += [f"Looks like a secret on this machine: {path}" for path in secret_files(repo)]
    said += [
        f"Too broad: {broad.file} allows {broad.rule}, which lets `{broad.command}` run without a question."
        for broad in audit(list(settings_files(repo, user).values()))
    ]
    said.append(f"This session's permission mode: {mode or 'unknown; look under the prompt'}.")
    return "\n".join(said)


def apply(repo: Path, limit: str, yes: bool, folder: str | None) -> str:
    """Applies one answer and records it in testing.md, where a rerun and the other skills read it."""
    path = repo / gate_record.TESTING_DOC
    doc = path.read_text()
    if limit == "red-stop":
        if yes and not any(row.fast for row in gate_record.rows(doc)):
            raise LimitsError("no recorded gate is marked fast, so the red stop has nothing to run here")
        path.write_text(gate_record.set_limit(doc, gate_record.RED_STOP, "on" if yes else "off"))
        return "The red stop is on for runs whose branch starts from this commit or later." if yes else "Left off."
    if not yes:
        path.write_text(gate_record.set_limit(doc, LINES[limit], DECLINED))
        return f"{LINES[limit]}: declined."
    rules = lock_rules(limit, repo, folder)
    added = add_deny(repo / COMMITTED, rules)
    place = f" ({PurePosixPath((folder or '').strip('/'))})" if limit == HELD_BACK else ""
    path.write_text(gate_record.set_limit(doc, LINES[limit], WRITTEN + place))
    return f"{LINES[limit]}: {COMMITTED} denies {', '.join(rules)}" + ("." if added else ", as it did before.")


def written_rules(repo: Path) -> list[str]:
    """The rules of every lock group that testing.md records as written."""
    doc = (repo / gate_record.TESTING_DOC).read_text()
    rules = []
    for group, name in LINES.items():
        answer = gate_record.limit(doc, name) or ""
        if answer.startswith(WRITTEN):
            rules += lock_rules(group, repo, answer.removeprefix(WRITTEN).strip(" ()"))
    return rules


def permission_mode(config: Path, session: str) -> str | None:
    """The mode Claude Code last recorded in this session's transcript."""
    for path in config.glob(f"projects/*/{session}.jsonl") if session else ():
        modes = re.findall(r'"permissionMode":\s*"([^"]+)"', path.read_text(errors="replace"))
        return modes[-1] if modes else None
    return None


def main(argv: list[str] | None = None, start: Callable = lock_proof.start) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("report")
    commands.add_parser("prove")
    answer = commands.add_parser("answer")
    answer.add_argument("limit", choices=("red-stop", *LINES))
    answer.add_argument("yes", choices=("yes", "no"))
    answer.add_argument("--folder")
    commands.add_parser("lock-file").add_argument("path")
    drop = commands.add_parser("drop")
    drop.add_argument("rule")
    drop.add_argument("--from", dest="file", choices=("committed", "local", "user"), required=True)
    args = parser.parse_args(argv)
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or claude_config.CLAUDE_DIR)
    try:
        repo = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        if args.command == "report":
            mode = permission_mode(config, os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
            print(report(repo, config / "settings.json", mode))
        elif args.command == "answer":
            print(apply(repo, args.limit, args.yes == "yes", args.folder))
        elif args.command == "lock-file":
            print(lock_file(repo, args.path))
        elif args.command == "drop":
            path = settings_files(repo, config / "settings.json")[args.file]
            remove_allow(path, args.rule)
            print(f"Removed {args.rule} from {path}.")
        else:
            proofs = lock_proof.prove(repo, written_rules(repo), start)
            print("\n".join(str(proof) for proof in proofs) or "No lock is written here, so there is nothing to prove.")
            return int(any(proof.outcome != lock_proof.HELD for proof in proofs))
    except (LimitsError, ClaudeConfigError, lock_proof.ProofError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
