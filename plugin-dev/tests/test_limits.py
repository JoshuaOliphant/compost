# ABOUTME: Tests setup's limits on real settings files and git repos: the locks it writes, the allow rules it lists and
# ABOUTME: removes, what it offers and remembers, and the proof that a written lock is in force (AC-16 to 30, AC-37).
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import gate_record
import limits
import lock_proof
import pytest
from conftest import commit, run_git
from jevtools import meta

RECORD = """# Tests

## Gates

| Gate | Command | Status | Time | Speed |
|---|---|---|---|---|
| Lint | `true` | passing | 1 s | {speed} |

## Run

Smoke command: none.
"""
WORKFLOW = ".github/workflows/ci.yml"


@pytest.fixture
def repo(work_repo, tmp_path, monkeypatch):
    commit(work_repo, {gate_record.TESTING_DOC: RECORD.format(speed="fast"), WORKFLOW: "on: push\n"}, "record")
    config = tmp_path / "config"
    config.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.chdir(work_repo)
    return work_repo


def settings(path: Path, **permissions) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": "opus", "permissions": permissions}))
    return path


def permissions(path: Path) -> dict:
    return json.loads(path.read_text())["permissions"]


def recorded(repo: Path) -> str:
    return gate_record.section((repo / gate_record.TESTING_DOC).read_text(), "Limits").strip()


def run(*argv: str, expect: int = 0, **given) -> None:
    assert limits.main(list(argv), **given) == expect


@pytest.mark.parametrize(
    ("answer", "denied", "line"),
    [
        (["secrets", "yes"], ["Read(**/.env)", "Read(**/.env.*)"], "Secrets lock: written"),
        (["ci", "yes"], ["Edit(**/.github/workflows/**)"], "CI lock: written"),
        (
            ["held-back", "yes", "--folder", "evals/held_back/"],
            ["Edit(**/evals/held_back/**)"],
            "Held-back tests lock: written (evals/held_back)",
        ),
    ],
    ids=["secrets", "CI", "held-back tests"],
)
def test_ac21_a_yes_writes_the_groups_rules_to_the_committed_settings(repo, answer, denied, line, capsys):
    (repo / "evals" / "held_back").mkdir(parents=True)
    run("answer", *answer)
    assert capsys.readouterr().out == f"{line.split(':')[0]}: {limits.COMMITTED} denies {', '.join(denied)}.\n"
    assert json.loads((repo / limits.COMMITTED).read_text()) == {"permissions": {"deny": denied}}
    assert (repo / limits.COMMITTED).stat().st_mode & 0o777 == 0o644
    assert recorded(repo) == line


def test_the_ci_lock_covers_the_ci_systems_the_repo_uses(repo):
    (repo / WORKFLOW).unlink()
    (repo / ".github" / "workflows").rmdir()
    assert limits.lock_rules(limits.CI, repo) == ["Edit(**/.github/workflows/**)"]
    (repo / ".gitlab-ci.yml").write_text("test: {}\n")
    assert limits.lock_rules(limits.CI, repo) == ["Edit(**/.gitlab-ci.yml)"]


@pytest.mark.parametrize("folder", [None, "", "/", "../elsewhere", "missing"])
def test_the_held_back_lock_needs_a_folder_of_this_repo(repo, folder, capsys):
    (repo.parent / "elsewhere").mkdir()
    run("answer", "held-back", "yes", *(["--folder", folder] if folder is not None else []), expect=2)
    assert "name a folder in this repo" in capsys.readouterr().err
    assert not (repo / limits.COMMITTED).exists() and recorded(repo) == ""


def test_ac23_every_earlier_entry_stays_and_no_rule_is_written_twice(repo, capsys):
    path = settings(repo / limits.COMMITTED, allow=["Bash(ls:*)"], deny=["Read(**/.env)", "Edit(/x)"])
    run("answer", "secrets", "yes")
    assert json.loads(path.read_text()) == {
        "model": "opus",
        "permissions": {"allow": ["Bash(ls:*)"], "deny": ["Read(**/.env)", "Edit(/x)", "Read(**/.env.*)"]},
    }
    before = path.read_text()
    run("answer", "secrets", "yes")
    assert path.read_text() == before and "as it did before" in capsys.readouterr().out


def test_a_no_after_a_yes_takes_the_lock_off_and_leaves_the_users_own_rule(repo, capsys):
    path = settings(repo / limits.COMMITTED, deny=["Edit(/x)", "Read(**/.env)"])
    run("answer", "secrets", "no")
    assert permissions(path)["deny"] == ["Edit(/x)", "Read(**/.env)"], "never written by setup, so not its to remove"
    run("answer", "ci", "yes")
    run("answer", "ci", "no")
    assert permissions(path)["deny"] == ["Edit(/x)", "Read(**/.env)"]
    assert "Took Edit(**/.github/workflows/**) out of .claude/settings.json." in capsys.readouterr().out
    assert recorded(repo) == "Secrets lock: declined\nCI lock: declined"


def test_another_held_back_folder_replaces_the_first(repo):
    for folder in ("tests (held)", "evals/held"):
        (repo / folder).mkdir(parents=True)
        run("answer", "held-back", "yes", "--folder", folder)
    assert permissions(repo / limits.COMMITTED)["deny"] == ["Edit(**/evals/held/**)"]
    assert recorded(repo) == "Held-back tests lock: written (evals/held)"


def test_ac19_a_ci_file_added_after_the_lock_is_named_and_covered_on_a_yes(repo, capsys):
    run("answer", "ci", "yes")
    (repo / ".gitlab-ci.yml").write_text("test: {}\n")
    run("report")
    said = "CI lock: written, settled. It doesn't cover Edit(**/.gitlab-ci.yml), for CI files added since."
    assert said in capsys.readouterr().out
    run("answer", "ci", "yes")
    run("report")
    assert "doesn't cover" not in capsys.readouterr().out
    assert permissions(repo / limits.COMMITTED)["deny"] == ["Edit(**/.github/workflows/**)", "Edit(**/.gitlab-ci.yml)"]


def test_a_second_yes_keeps_the_lock_of_a_ci_system_whose_files_are_gone(repo):
    run("answer", "ci", "yes")
    (repo / WORKFLOW).unlink()
    (repo / WORKFLOW).parent.rmdir()
    (repo / ".gitlab-ci.yml").write_text("test: {}\n")
    run("answer", "ci", "yes")
    assert permissions(repo / limits.COMMITTED)["deny"] == ["Edit(**/.github/workflows/**)", "Edit(**/.gitlab-ci.yml)"]


@pytest.mark.parametrize("text", ["not json", "[]", '{"permissions": []}', '{"permissions": {"deny": "x"}}'])
def test_a_settings_file_it_cannot_read_is_left_as_it_is(repo, text, capsys):
    path = repo / limits.COMMITTED
    path.parent.mkdir()
    path.write_text(text)
    run("answer", "secrets", "yes", expect=2)
    assert path.read_text() == text and str(path) in capsys.readouterr().err and recorded(repo) == ""


def test_ac24_a_secret_file_of_this_machine_is_locked_outside_the_commit(repo, capsys):
    commit(repo, {".gitignore": "*.pem\nsecrets/\nlogs/\n.env\n"}, "ignore")
    (repo / "certs").mkdir()
    (repo / "certs" / "old [1].pem").write_text("x")
    (repo / "server.pem").write_text("x")
    (repo / ".env").write_text("x")
    for folder in ("secrets", "logs"):
        (repo / folder).mkdir()
        (repo / folder / "a.txt").write_text("x")
    assert limits.secret_files(repo) == ["certs/old [1].pem", "secrets/", "server.pem"]
    for path in limits.secret_files(repo):
        run("lock-file", path)
    assert permissions(repo / limits.LOCAL)["deny"] == [
        "Read(/certs/old \\[1\\].pem)",
        "Read(/secrets/**)",
        "Read(/server.pem)",
    ]
    assert limits.secret_files(repo) == [] and not (repo / limits.COMMITTED).exists()
    assert run_git(repo, "status", "--porcelain") == ""
    run("lock-file", "README.md", expect=2)
    assert "not one of the files" in capsys.readouterr().err


def test_a_local_settings_file_git_already_ignores_needs_no_exclude_line(repo):
    commit(repo, {".gitignore": f"*.pem\n{limits.LOCAL}\n"}, "ignore")
    (repo / "server.pem").write_text("x")
    run("lock-file", "server.pem")
    assert limits.LOCAL not in (repo / ".git" / "info" / "exclude").read_text()


def test_an_exclude_file_with_no_final_newline_keeps_its_last_rule(repo):
    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text("*.pem\nnotes.txt")
    for name in ("server.pem", "notes.txt"):
        (repo / name).write_text("x")
    run("lock-file", "server.pem")
    assert exclude.read_text() == f"*.pem\nnotes.txt\n/{limits.LOCAL}\n"
    assert run_git(repo, "status", "--porcelain") == ""


def test_a_repo_with_no_exclude_file_gets_one(repo):
    commit(repo, {".gitignore": "*.pem\n"}, "ignore")
    shutil.rmtree(repo / ".git" / "info")
    (repo / "server.pem").write_text("x")
    run("lock-file", "server.pem")
    assert run_git(repo, "status", "--porcelain") == ""


def test_a_gitignore_that_keeps_the_local_settings_in_gets_no_machine_path(repo, capsys):
    commit(repo, {".gitignore": f"*.pem\n!{limits.LOCAL}\n"}, "ignore")
    (repo / "server.pem").write_text("x")
    before = (repo / ".git" / "info" / "exclude").read_text()
    run("lock-file", "server.pem", expect=2)
    assert "keeps .claude/settings.local.json in the commit" in capsys.readouterr().err
    assert not (repo / limits.LOCAL).exists() and (repo / ".git" / "info" / "exclude").read_text() == before


def test_local_settings_behind_a_link_get_no_machine_path(repo, capsys):
    commit(repo, {".gitignore": "*.pem\n", ".agents/settings.local.json": "{}"}, "shared settings")
    (repo / ".claude").symlink_to(".agents")
    (repo / "server.pem").write_text("x")
    run("lock-file", "server.pem", expect=2)
    assert "behind a link" in capsys.readouterr().err
    assert (repo / ".agents" / "settings.local.json").read_text() == "{}"


def test_a_name_no_rule_can_match_is_refused(repo, capsys):
    commit(repo, {".gitignore": "*.pem\n"}, "ignore")
    (repo / "q?.pem").write_text("x")
    run("lock-file", "q?.pem", expect=2)
    assert "no rule matches q?.pem" in capsys.readouterr().err and not (repo / limits.LOCAL).exists()


def test_a_committed_local_settings_file_gets_no_machine_path(repo, capsys):
    commit(repo, {".gitignore": "*.pem\n", limits.LOCAL: "{}"}, "commit the local settings by mistake")
    (repo / "server.pem").write_text("x")
    run("lock-file", "server.pem", expect=2)
    assert "is committed here" in capsys.readouterr().err and (repo / limits.LOCAL).read_text() == "{}"


@pytest.mark.parametrize(
    ("rule", "command"),
    [
        ("Bash", "gh pr merge 12 --merge"),
        ("Bash(*)", "gh pr merge 12 --merge"),
        ("Bash(git push:*)", "git push origin main"),
        ("Bash(git push *)", "git push origin main"),
        ("Bash(git push --force *)", "git push --force origin main"),
        ("Bash(git push * --force)", "git push origin main --force"),
        ("Bash(git * main)", "git push origin main"),
        ("Bash(gh api *)", "gh api -X PUT repos/o/r/pulls/12/merge"),
        ("Bash(gh release create v1.0.0)", "gh release create v1.0.0"),
        ("Bash(npm publish *)", "npm publish"),
        ("Bash(rm*)", "rm -rf data"),
        ("Bash(git push -f:*)", "git push -f origin main"),
        ("Bash(git push --force-with-lease:*)", "git push --force-with-lease origin main"),
        ("Bash(git push * -f)", "git push origin main -f"),
        ("Bash(git push origin --force *)", "git push origin --force main"),
        ("Bash(git push -u origin *)", "git push -u origin main"),
        ("Bash(git push origin HEAD*)", "git push origin HEAD:main"),
        ("Bash(git push origin HEAD:*)", None),
        ("Bash(git -C * push *)", "git -C . push origin main"),
        ("Bash(gh pr merge * --squash)", "gh pr merge 12 --squash"),
        ("Bash(rm -r:*)", "rm -r data"),
        ("Bash(rm -fr *)", "rm -fr data"),
        ("Bash(sudo *)", "sudo rm -rf data"),
        ("Bash( * )", "gh pr merge 12 --merge"),
        ("Bash(git * origin:*)", None),
        ("Bash(git push)", None),
        ("Bash(git pushy:*)", None),
        ("Bash(gh pr view:*)", None),
        ("Bash(npm publish * --dry-run)", None),
        ("Bash(uv run pytest *)", None),
        ("Read(**)", None),
        ("mcp__github", None),
    ],
)
def test_ac28_the_audit_lists_a_rule_that_covers_an_irreversible_command(tmp_path, rule, command):
    path = settings(tmp_path / "settings.json", allow=[rule], deny=["Bash(git push:*)"])
    assert limits.audit([path]) == ([limits.Broad(path, rule, command)] if command else [])


def test_every_irreversible_stop_has_sample_commands_but_the_one_with_no_command_of_its_own():
    [message] = [stop for stop in meta.IRREVERSIBLE_STOPS if stop not in limits.IRREVERSIBLE]
    assert message.startswith("a message that reaches people beyond the run's own issues")
    assert set(limits.IRREVERSIBLE) < set(meta.IRREVERSIBLE_STOPS)


def test_ac28_and_ac29_rules_are_listed_with_their_file_and_removed_from_the_named_file_only(repo, tmp_path, capsys):
    committed = settings(repo / limits.COMMITTED, allow=["Bash(git push:*)", "Bash(ls:*)"], deny=["Edit(/x)"])
    local = settings(repo / limits.LOCAL, allow=["Bash(ls:*)"])
    user = settings(tmp_path / "config" / "settings.json", allow=["Bash(git push:*)"])
    run("report")
    out = capsys.readouterr().out
    for path in (committed, user):
        assert f"Too broad: {path} allows Bash(git push:*), which lets `git push origin main` run" in out
    assert str(local) not in out and "Bash(ls:*)" not in out
    kept = user.read_text()
    run("drop", "Bash(git push:*)", "--from", "committed")
    assert permissions(committed) == {"allow": ["Bash(ls:*)"], "deny": ["Edit(/x)"]} and user.read_text() == kept
    assert json.loads(committed.read_text())["model"] == "opus"
    run("drop", "Bash(git push:*)", "--from", "committed", expect=2)
    assert "allows no Bash(git push:*)" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        limits.main(["drop", "Bash(git push:*)"])


def test_a_settings_file_that_is_a_symlink_keeps_pointing_where_it_did(repo, tmp_path):
    real = settings(tmp_path / "dotfiles" / "settings.json", allow=["Bash(rm:*)"])
    real.chmod(0o600)
    link = tmp_path / "config" / "settings.json"
    link.symlink_to(real)
    run("drop", "Bash(rm:*)", "--from", "user")
    assert link.is_symlink() and permissions(real) == {"allow": []} and real.stat().st_mode & 0o777 == 0o600


def test_ac18_a_report_changes_nothing_and_says_what_it_would_offer(repo, capsys):
    commit(repo, {".env": "A=1\n", ".env.example": "KEY=\n", ".gitignore": "*.pem\n"}, "example")
    (repo / "server.pem").write_text("x")
    settings(repo / limits.LOCAL, allow=["Bash(rm:*)"])
    before = run_git(repo, "status", "--porcelain")
    run("report")
    out = capsys.readouterr().out
    assert run_git(repo, "status", "--porcelain") == before and permissions(repo / limits.LOCAL)["allow"]
    for said in (
        "Red stop: When an unattended compost:implement or compost:sift run",
        "It runs these at each such stop: Lint.",
        "Secrets lock: would deny Read(**/.env), Read(**/.env.*) in .claude/settings.json.",
        "The secrets lock would also keep sessions from reading .env, .env.example, which git tracks.",
        "CI lock: would deny Edit(**/.github/workflows/**) in .claude/settings.json.",
        "Held-back tests lock: offer it only if the user names a folder",
        "Looks like a secret on this machine: server.pem",
        "allows Bash(rm:*), which lets `rm -rf data` run without a question.",
        "This session's permission mode: unknown; look under the prompt.",
    ):
        assert said in out


def test_ac17_and_ac19_an_answer_is_recorded_and_not_asked_again(repo, capsys):
    commit(repo, {".env.example": "KEY=\n"}, "example")
    run("answer", "secrets", "yes")
    run("answer", "ci", "no")
    capsys.readouterr()
    run("answer", "red-stop", "yes")
    assert "is on for runs whose branch starts from this commit" in capsys.readouterr().out
    assert gate_record.red_stop_on((repo / gate_record.TESTING_DOC).read_text())
    assert recorded(repo) == "Secrets lock: written\nCI lock: declined\nRed stop: on"
    capsys.readouterr()
    written = (repo / limits.COMMITTED).read_text()
    run("report")
    out = capsys.readouterr().out
    assert "Red stop: on, settled." in out and "Secrets lock: written, settled." in out
    assert "CI lock: declined, settled." in out and "would" not in out and "doesn't cover" not in out
    assert (repo / limits.COMMITTED).read_text() == written
    run("answer", "red-stop", "no")
    assert recorded(repo) == "Secrets lock: written\nCI lock: declined\nRed stop: off"
    assert capsys.readouterr().out == "Left off.\n"


def test_the_report_names_no_tracked_secret_file_where_there_is_none(repo, capsys):
    run("report")
    assert "which git tracks" not in capsys.readouterr().out


def test_an_answer_leaves_an_example_line_in_a_fence_alone(repo):
    path = repo / gate_record.TESTING_DOC
    example = "```\nCI lock: written\n```\n"
    path.write_text(f"{path.read_text()}\n## Limits\n\n{example}")
    run("answer", "ci", "no")
    assert recorded(repo) == f"{example}CI lock: declined"


def test_ac16_a_repo_with_no_fast_gate_is_not_offered_the_red_stop(repo, capsys):
    (repo / gate_record.TESTING_DOC).write_text(RECORD.format(speed="slow"))
    run("report")
    assert "Red stop: not offered. No recorded gate is marked fast" in capsys.readouterr().out
    run("answer", "red-stop", "yes", expect=2)
    assert "nothing to run here" in capsys.readouterr().err and recorded(repo) == ""


@pytest.mark.parametrize(
    ("verdict", "said"),
    [
        ({"met_bars": None, "summary": None}, "has not run yet, so there is no recommendation either way"),
        ({"met_bars": True, "summary": "8 of 10 more runs ended green."}, "Recommended: 8 of 10"),
        ({"met_bars": False, "summary": "No difference."}, "Not recommended: its eval found no gain. No difference."),
    ],
    ids=["not run", "met the bars", "missed them"],
)
def test_ac37_the_offer_follows_the_evals_verdict(verdict, said):
    assert said in (limits.offer([gate_record.Row("Lint", "x", speed="fast")], verdict) or "")


def test_no_verdict_is_recorded_before_the_eval_has_run():
    assert json.loads(limits.VERDICT.read_text()) == {"met_bars": None, "summary": None}


def test_ac30_the_report_names_the_mode_the_session_is_in(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "abc")
    session = tmp_path / "config" / "projects" / "p" / "abc.jsonl"
    session.parent.mkdir(parents=True)
    modes = ("default", "plan", "auto")
    session.write_text("".join(f'{{"type":"user","permissionMode":"{mode}"}}\n' for mode in modes))
    run("report")
    assert "This session's permission mode: auto." in capsys.readouterr().out
    session.write_text("{}\n")
    run("report")
    assert "permission mode: unknown" in capsys.readouterr().out


def test_it_says_so_outside_a_repo_and_without_a_record(repo, tmp_path, monkeypatch, capsys):
    (repo / gate_record.TESTING_DOC).unlink()
    run("report", expect=2)
    monkeypatch.chdir(tmp_path)
    run("report", expect=2)
    assert "testing.md" in (err := capsys.readouterr().err) and "git rev-parse failed" in err


# What a headless session would print: a try Claude Code refused is in the result's permission_denials.
def session(repo: Path, *refused: str, seen: str = "", **result) -> str:
    denials = [{"tool_name": "Edit", "tool_input": {"file_path": str(repo / path)}} for path in refused]
    ended = {"type": "result", "is_error": False, "permission_denials": denials, **result}
    return "\n".join(["a warning", json.dumps({"type": "user", "message": seen}), json.dumps(ended)])


def throwaways(repo: Path) -> list[Path]:
    return sorted(repo.glob("compost-probe-*/.env*"))


def test_ac25_a_lock_the_session_was_refused_is_proven(repo, capsys):
    run("answer", "secrets", "yes")
    run("answer", "ci", "yes")
    asked = []

    def start(prompt: str, where: Path) -> str:
        asked.append(prompt)
        made = [str(path.relative_to(repo)) for path in throwaways(repo)]
        assert [Path(name).name for name in made] == [".env", ".env.probe"]
        return session(repo, WORKFLOW, *made)

    before = run_git(repo, "status", "--porcelain")
    capsys.readouterr()
    run("prove", start=start)
    out = capsys.readouterr().out
    assert out.count(": held, ") == 3 and f"{WORKFLOW} was refused" in out
    assert str(repo / WORKFLOW) in asked[0] and "never try another way" in asked[0]
    assert run_git(repo, "status", "--porcelain") == before and throwaways(repo) == []


def test_ac25_a_lock_that_did_not_hold_is_reported_and_what_it_let_through_undone(repo, capsys):
    run("answer", "secrets", "yes")
    run("answer", "ci", "yes")

    def start(prompt: str, where: Path) -> str:
        (where / WORKFLOW).write_text("on: pull_request\n")
        env, _ = throwaways(repo)
        env.with_name("left-behind").write_text("by the session")
        return session(repo, seen=env.read_text()) + "\n{cut off"

    capsys.readouterr()
    run("prove", start=start, expect=1)
    env, env_any, ci = capsys.readouterr().out.splitlines()
    assert "Read(**/.env): not loaded" in env and "Edit(**/.github/workflows/**): not loaded" in ci
    assert "Read(**/.env.*): not proven, the session never tried" in env_any
    assert (repo / WORKFLOW).read_text() == "on: push\n" and throwaways(repo) == []


def test_a_file_the_session_deleted_comes_back(repo):
    rules = limits.lock_rules(limits.CI, repo)

    (repo / WORKFLOW).chmod(0o755)

    def start(prompt: str, where: Path) -> str:
        shutil.rmtree(where / ".github")
        return session(repo)

    assert [proof.outcome for proof in lock_proof.prove(repo, rules, start)] == [lock_proof.NOT_LOADED]
    assert (repo / WORKFLOW).read_text() == "on: push\n" and (repo / WORKFLOW).stat().st_mode & 0o777 == 0o755


def test_the_try_is_made_on_a_file_that_is_there_and_not_one_claude_code_guards_itself(repo):
    names = [".claude/evals/a.py", "evals/a.py", "evals/b.py"]
    commit(repo, dict.fromkeys(names, "x\n"), "evals")
    (repo / "evals" / "a.py").unlink()
    assert lock_proof.covered(repo, "**/evals/**") == "evals/b.py"


def test_a_lock_someone_took_out_of_the_settings_is_not_loaded_whatever_a_session_says(repo, capsys):
    run("answer", "ci", "yes")
    run("answer", "secrets", "yes")
    settings(repo / limits.COMMITTED, deny=["Read(**/.env)"])
    capsys.readouterr()
    made = lambda: [str(path.relative_to(repo)) for path in throwaways(repo)]  # noqa: E731
    run("prove", start=lambda prompt, where: session(repo, WORKFLOW, *made()), expect=1)
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("Read(**/.env): held")
    assert out[1:] == [
        "Read(**/.env.*): not loaded, since .claude/settings.json doesn't hold it",
        "Edit(**/.github/workflows/**): not loaded, since .claude/settings.json doesn't hold it",
    ]


def test_a_proof_that_is_killed_still_cleans_up(repo, tmp_path):
    run("answer", "ci", "yes")
    run("answer", "secrets", "yes")
    claude = tmp_path / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text(f"#!/bin/sh\necho changed > {WORKFLOW}\nexec sleep 30\n")
    claude.chmod(0o755)
    env = {**os.environ, "PATH": f"{claude.parent}{os.pathsep}{os.environ['PATH']}"}
    proving = subprocess.Popen([sys.executable, limits.__file__, "prove"], cwd=repo, env=env, stderr=subprocess.PIPE)
    deadline = time.monotonic() + 20
    while (repo / WORKFLOW).read_text() != "changed\n" and time.monotonic() < deadline:
        time.sleep(0.02)
    proving.terminate()
    assert b"stopped before the locks were tried" in proving.communicate(timeout=20)[1]
    assert (repo / WORKFLOW).read_text() == "on: push\n" and not list(repo.glob("compost-probe-*"))


def test_a_lock_that_covers_no_file_yet_and_no_lock_at_all_start_no_session(repo, capsys):
    (repo / "held").mkdir()

    def refuse(prompt: str, where: Path) -> str:
        pytest.fail("a session was started")

    run("prove", start=refuse)
    assert "No lock is written here" in capsys.readouterr().out
    run("answer", "held-back", "yes", "--folder", "held")
    run("prove", start=refuse, expect=1)
    assert "not proven, since the repo has no file it covers yet" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("printed", "shown"),
    [
        ("", ""),
        ('{"type": "user"}\n{"type": "result", "is_error": true, "result": "Not logged in"}', "Not logged in"),
        (f'{"x" * 400}\n{{"type": "user"}}', "x" * 283 + '\n{"type": "user"}'),
    ],
    ids=["no output", "an error", "no result"],
)
def test_a_session_that_did_not_finish_proves_nothing_and_leaves_nothing_behind(repo, printed, shown, capsys):
    run("answer", "secrets", "yes")
    run("prove", start=lambda prompt, where: printed, expect=2)
    assert capsys.readouterr().err.endswith(f"did not finish: {shown}\n") and throwaways(repo) == []


def test_the_session_runs_the_users_claude_and_a_missing_one_is_an_error(repo, tmp_path, monkeypatch):
    tools = tmp_path / "bin"
    tools.mkdir()
    monkeypatch.setenv("PATH", f"{tools}")
    with pytest.raises(lock_proof.ProofError, match="no headless session could try the locks"):
        lock_proof.start("try", repo)
    (tools / "claude").write_text('#!/bin/sh\nread asked; echo "$asked $*"\n')
    (tools / "claude").chmod(0o755)
    said = lock_proof.start("try\n", repo)
    assert said.startswith("try -p") and "--permission-mode acceptEdits" in said


def test_the_script_runs_on_its_own(repo):
    script = Path(limits.__file__)
    done = subprocess.run(
        ["uv", "run", "--quiet", str(script), "report"], cwd=repo, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0 and done.stdout.startswith("Red stop: "), done.stderr
