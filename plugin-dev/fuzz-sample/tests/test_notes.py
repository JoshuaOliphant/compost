from pathlib import Path

import pytest

from notes.cli import main


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("NOTES_HOME", str(tmp_path / "home"))
    return tmp_path


def test_a_note_can_be_added_edited_and_listed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["add", "buy milk"]) == 0
    assert main(["edit", "1", "buy oat milk"]) == 0
    capsys.readouterr()
    assert main(["list"]) == 0
    assert capsys.readouterr().out == "1: buy oat milk\n"


def test_a_trashed_note_comes_back(capsys: pytest.CaptureFixture[str]) -> None:
    main(["add", "a"])
    assert main(["rm", "1"]) == 0
    assert main(["restore", "1"]) == 0
    capsys.readouterr()
    main(["list"])
    assert capsys.readouterr().out == "1: a\n"


def test_a_note_in_the_trash_cant_be_edited(capsys: pytest.CaptureFixture[str]) -> None:
    """Issue 1."""
    main(["add", "a"])
    main(["rm", "1"])
    assert main(["edit", "1", "b"]) == 1
    assert "restore it first" in capsys.readouterr().err


def test_a_note_changed_on_both_sides_keeps_both(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["add", "a"])
    main(["export", str(home / "one")])
    monkeypatch.setenv("NOTES_HOME", str(home / "other"))
    main(["merge", str(home / "one")])
    main(["edit", "1", "theirs"])
    main(["export", str(home / "two")])
    monkeypatch.setenv("NOTES_HOME", str(home / "home"))
    main(["edit", "1", "mine"])
    capsys.readouterr()
    main(["merge", str(home / "two")])
    assert "changed on both sides" in capsys.readouterr().out
    main(["list"])
    assert capsys.readouterr().out == "1: mine\n2: theirs\n"
