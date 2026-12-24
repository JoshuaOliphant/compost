"""The short run of the fuzzer. See Fuzzing in docs/agents/testing.md."""

import json
import tempfile
from collections import Counter
from pathlib import Path

import pytest

import fuzz.__main__ as command
from fuzz.__main__ import NEEDED, kept
from fuzz.bugs import BUGS
from fuzz.hunt import ROOT, hunt, plant, seen
from fuzz.play import play
from fuzz.run import load


def test_the_same_histories_hold_every_time() -> None:
    known, news = kept(load(ROOT))
    assert news == []  # an open case still breaks, a fixed one doesn't
    found, did = hunt(2, known, batches=1, size=60)
    assert found == {}
    assert [n for n in NEEDED if not did[n]] == []


def test_a_run_writes_only_in_its_own_temporary_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, temp, bad = tmp_path / "home", tmp_path / "temp", tmp_path / "bad"
    for folder in (home, temp, bad):
        folder.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("NOTES_HOME", str(home / "notes"))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    case = [{"on": on, "run": ["add", "a"]} for on in "AB"]
    assert not play(load(ROOT), case).failed
    assert not [*home.iterdir(), *temp.iterdir()]
    stray = plant(
        bad,
        "store",
        "home.mkdir(parents=True",
        f"open({str(home / 'x')!r}, 'w'); home.mkdir(parents=True",
    )
    assert [*play(stray, case).failed] == ["outside: add"]
    assert not [*home.iterdir()]


class Here:
    """Stands in for the pool of processes: does the work at once, in this one."""

    def __enter__(self) -> "Here":
        return self

    def __exit__(self, *_: object) -> None: ...

    def submit(self, _hunt: object, *_: object) -> "Here":
        return self

    def result(self) -> tuple[dict, Counter]:
        return self.said

    def map(self, work: object, bugs: list) -> list:
        return [self.said] * len(bugs)


STEPS = [{"on": "A", "run": ["add", "milk"]}]
ENOUGH = Counter(NEEDED)


@pytest.mark.parametrize(
    ("found", "did", "change", "code"),
    [
        pytest.param({}, ENOUGH, {}, 0, id="nothing new"),
        pytest.param({"lost: add": STEPS}, ENOUGH, {}, 1, id="a new failure"),
        pytest.param({}, ENOUGH, {"steps": STEPS}, 1, id="an open case no longer breaks"),
        pytest.param({}, ENOUGH, {"status": "fixed"}, 1, id="a fixed case is back"),
        pytest.param({}, ENOUGH, {"name": "lost: other"}, 1, id="a case breaks another way"),
        pytest.param({}, Counter(NEEDED[1:]), {}, 2, id="it did too little"),
        pytest.param({"lost: add": STEPS}, Counter(), {}, 2, id="too little wins over news"),
    ],
)
def test_what_a_run_says(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    found: dict,
    did: Counter,
    change: dict,
    code: int,
) -> None:
    case = json.loads((ROOT / "fuzz/cases/9-refused-add-starts-with-a-dash.json").read_text())
    (tmp_path / "case.json").write_text(json.dumps(case | change))
    monkeypatch.setattr(command, "KEPT", tmp_path)
    monkeypatch.setattr(command, "REPORT", tmp_path / "report")
    monkeypatch.setattr(Here, "said", (found, did), raising=False)
    monkeypatch.setattr(command, "ProcessPoolExecutor", Here)
    assert command.pursue(1, set()) == code


def test_the_proof_fails_when_a_bug_goes_unseen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(command, "ProcessPoolExecutor", Here)
    monkeypatch.setattr(Here, "said", (3, "lost: add"), raising=False)
    assert command.prove() == 0
    monkeypatch.setattr(Here, "said", (0, ""))
    assert command.prove() == 2


def test_a_planted_bug_is_seen_and_a_harmless_change_is_not() -> None:
    lost = next(bug for bug in BUGS if bug[0] == "rm deletes the note")
    assert seen(lost, set())[0]
    assert seen(("reads the same", "cli", '"nothing here"', '"nothing " + "here"'), set(), 100) == (
        0,
        "",
    )
    assert "0 times" in seen(("gone from the code", "cli", "no such line", ""), set())[1]


def test_a_case_plays_again_with_each_steps_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert command.replay(ROOT / "fuzz/cases/1-wrong-edit-should-have-refused.json") == 0
    assert "restore it first" in capsys.readouterr().out
    assert command.replay(ROOT / "fuzz/cases/9-refused-add-starts-with-a-dash.json") == 1
    assert "BROKE refused: add: starts with a dash" in capsys.readouterr().out
