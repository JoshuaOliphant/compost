"""Makes up histories of two devices, plays them on the app and checks what it promises.

The promises and their sources are in issue 2. The model is the fuzzer's own: it knows which
version of a note each device has seen, which the app does not keep, so it can tell a newer text
from an older one. A failure's name is `promise: command: situation: what is odd about the text`.
"""

import json
import re
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from hypothesis import strategies as st

from fuzz.run import CLOCK, OUTSIDE, Main, Ran, both, finish, run, start

SAVED = Path(__file__).parent / "saved" / "notes.json"
"""A long notebook, some of it in the trash, as the first version saved it. Never write it anew: it is
how an upgrade that can't read an older notebook shows. The same file is there to merge, as an export
from a device that hasn't been upgraded."""
OLD = "shared/old.json"

WORDS = [
    "milk",
    "eggs",
    "tea",
    "jam",
    "oats",
    "figs",
    "rice",
    "soap",
    "corn",
    "salt",
    "beer",
    "kale",
]
ODD = {
    " ": "blank",
    "-5 socks": "starts with a dash",
    "-x": "starts with a dash",
    "two\nlines": "two lines",
    "caf\u00e9 \U0001f375": "not ASCII",
    "bad\udcffbyte": "undecodable",
    "  far  ": "spaces around",
    "long " * 2000 + "end": "long",
}
CUTS = [[how, at] for how in ("full", "kill") for at in (1, 2, 3, 4, 5, 6, "after 0", "after 30")]
CUTS_FULL = [cut for cut in CUTS if cut[0] == "full"]
CUTS.sort(key=lambda cut: str(cut[1]))
MOVES = st.tuples(
    st.sampled_from(["skip", "add"] + ["edit"] * 4 + ["sync"] * 3 + ["meet"] * 3  # "skip" is what shrinking falls to
                    + ["rm", "rm", "restore", "back", "back", "export", "merge", "wait", "fail"]),
    st.sampled_from("AB"),
    st.sampled_from([0, 0, 0, 0, 1, 1, 2, 8, 9]),  # 8 and 9 pick what is likely to be refused
    st.sampled_from(WORDS * 8 + list(ODD)),
    st.sampled_from([None] * 100 + CUTS + ["at once"] * 8),
)  # fmt: skip


def steps(moves: list[tuple], saved: bool = False) -> list[dict]:
    """Turn moves into commands that mostly make sense, by a rough count of what is there."""
    live: dict[str, set[int]] = {"A": set(), "B": set()}
    trash: dict[str, set[int]] = {"A": set(), "B": set()}
    files: list[str] = []
    case: list[dict] = []
    last: dict[int, str] = {}  # the last text typed for a note, on either device

    def step(on: str, argv: list[str], extra) -> None:
        if argv[-1] in WORDS:  # two notes with the same text can't be told apart
            argv = [*argv[:-1], f"{argv[-1]} {chr(97 + len(case) % 26)}"]
        extra = {"at once": 3 + len(case) % 2} if extra == "at once" else {"cut": extra}
        if extra.get("cut") and len(case) % 2:
            extra["left"] = True  # the person doesn't try again
        if argv[0] == "edit":
            last[int(argv[1])] = argv[2]
        elif argv[0] == "add":
            last[max(live[on], default=1)] = argv[1]
        case.append({"on": on, "run": argv, **{k: v for k, v in extra.items() if v}})

    if saved:
        case.append({"start": "saved"})
        files.append(OLD)
        step("B", ["merge", OLD], None)
        live["B"] |= live["A"]
        for note in json.loads(SAVED.read_text()):
            (trash if note["trashed"] else live)["A"].add(note["id"])

    def export(on: str, pick: int, extra) -> str:
        name = f"shared/{on}{len(files)}.json"
        if files and (pick == 9 or files[-1].endswith("new")):
            name = files[-1].replace("new", "json")
        elif pick == 8:
            name = name.replace("json", "new")
        files.append(name)
        step(on, ["export", name], extra)
        return name

    for kind, on, pick, text, extra in moves:
        if (
            kind == "fail" and live["A"] & live["B"]
        ):  # an export fails after an edit, then theirs come
            note = str(min(live["A"] & live["B"]))
            other = "BA"["AB".index(on)]
            step(on, ["edit", note, "salt"], None)
            full = CUTS_FULL[pick % len(CUTS_FULL)]
            step(on, ["export", f"shared/{on}{len(files)}.json"], full)
            case[-1]["left"] = True
            files.append(case[-1]["run"][1])
            step(other, ["edit", note, "corn"], None)
            on, kind = other, "sync"
        if kind == "meet":  # both change the oldest note, then one takes the other's
            for device, word in (("A", text), ("B", "soap")):
                first = str(min(live[device], default=0))
                step(device, ["edit", first, word] if first != "0" else ["add", word], None)
                live[device] |= set() if live[device] else {len(trash[device]) + 1}
            kind = "sync"
        every = sorted(live[on] | trash[on])
        goal = trash[on] if kind == "restore" and trash[on] else live[on]
        pool = {8: trash[on], 9: {len(every) + 1}}.get(pick, goal)
        choice = sorted(pool or every or {1}, reverse=kind == "rm")  # edits meet on the oldest
        number = choice[pick % len(choice)]
        if kind == "wait":
            case.append({"days": 40})
            continue
        if kind == "skip":
            for i in range(10 if pick == 9 else 0):  # now and then, a notebook with many notes
                live[on].add(len(live[on] | trash[on]) + 1)
                step(on, ["add", f"many {'abcdefghij'[i]}"], None)
            continue
        if kind == "restore" and not trash[on] and pick < 8:
            kind = "rm"
        if kind == "add" or (not live[on] and pick < 8 and kind not in ("restore", "merge")):
            live[on] |= {len(every) + 1} if text.strip() else set()
            step(on, ["add", text], extra)
        elif kind == "back":
            step(on, ["rm", str(number)], None)
            step(on, ["restore", str(number)], extra)
        elif kind == "edit":
            if pick == 2 and last.get(number, "").split(" ")[0] in WORDS:
                text = last[number].upper()  # differs only in its capitals
            step(on, ["edit", str(number), text], extra)
        elif kind == "rm" or kind == "restore":
            gone, back = (live, trash) if kind == "rm" else (trash, live)
            if number in gone[on]:
                gone[on].remove(number)
                back[on].add(number)
            step(on, [kind, str(number)], extra)
        elif kind == "export":
            export(on, pick, extra)
        else:
            to = "BA"["AB".index(on)] if kind == "sync" else on
            name = files[-1 - pick % len(files)] if files and pick < 9 else "shared/none.json"
            if kind == "sync":
                name = export(on, 0, extra if pick in (1, 2) else None)
                live[to] |= live[on] - trash[to]
            step(to, ["merge", name], extra if kind == "merge" or pick not in (1, 2) else None)
    return case


CASES = st.builds(
    steps, st.lists(MOVES, min_size=5, max_size=12), st.sampled_from([False] * 11 + [True])
)


@dataclass(frozen=True)
class Slot:
    text: str
    id: int
    seen: frozenset[int]
    trashed: bool = False
    last: int | None = None
    """The version a merge last brought in under this number."""
    between: bool = False
    """There was an export since that merge."""


Device = dict[int, Slot]


class Player:
    def __init__(self, main: Main, root: Path):
        self.main, self.root = main, root
        self.devices: dict[str, Device] = {"A": {}, "B": {}}
        self.files: dict[str, Device] = {}
        self.texts: list[str] = []  # by version id
        self.out: set[tuple[str, str]] = set()  # device and text, for each text it has exported
        self.failed: dict[str, str] = {}
        self.did: Counter[str] = Counter()
        self.log: list[str] = []
        for folder in ("A", "B", "shared"):
            (root / folder).mkdir()

    def fail(self, promise: str, where: str, why: str, *texts: str) -> None:
        odd = sorted({ODD[t] for t in texts if t in ODD})
        self.failed.setdefault(": ".join([promise, where, *odd]), why)

    def new(self, text: str) -> Slot:
        self.texts.append(text)
        return Slot(text, len(self.texts) - 1, frozenset({len(self.texts) - 1}))

    def tree(self) -> dict[str, bytes]:
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}  # fmt: skip

    def saved(self) -> bool:
        """Device A has the notebook that the first version saved."""
        notes = json.loads(SAVED.read_text())
        (self.root / "A" / ".notes").mkdir()
        shutil.copy(SAVED, self.root / "A" / ".notes" / "notes.json")
        want = {n["id"]: replace(self.new(n["text"]), trashed=n["trashed"]) for n in notes}
        self.out |= {("A", n["text"]) for n in notes if n["base"] == n["text"]}
        live = [n for n in notes if not n["trashed"]]
        (self.root / OLD).write_text(json.dumps(live))
        self.files[OLD] = {n["id"]: want[n["id"]] for n in live}
        now = self.look("A")
        if now is not None and now != {n: (s.text, s.trashed) for n, s in want.items()}:
            self.fail("lost", "opening an older notebook", f"now {now}")
        self.devices["A"] = self.adopt({}, now or {}, want)
        self.did["an older notebook"] += 1
        return now is not None

    def look(self, on: str) -> dict[int, tuple[str, bool]] | None:
        """What `list` shows a person. None when it can't be read."""
        seen: dict[int, tuple[str, bool]] = {}
        texts = [s.text for s in self.devices[on].values()]
        both_lists = (["list"], ["list", "--trash"])
        started = [start(self.main, argv, on, self.root) for argv in both_lists]
        for argv, ran in zip(both_lists, [finish(*s) for s in started], strict=True):
            self.log.append(ran.out)
            notes = parse(ran.out, sorted(set(self.texts), key=len, reverse=True))
            if ran.code or notes is None or any(n in seen for n, _ in notes):
                self.fail("stuck", "list", f"{ran}", *texts)
                return None
            seen |= {n: (text, len(argv) == 2) for n, text in notes}
        self.did["list"] += 1
        return seen

    def step(self, step: dict) -> bool:
        """Play one step and check every promise. False when the history can't go on."""
        if days := step.get("days"):
            CLOCK["days"] += days
            self.log.append(f"{days} days pass")
            self.did["days pass"] += 1
            return True
        if step.get("start"):
            return self.saved()
        on, argv, cut = step["on"], step["run"], step.get("cut")
        if len(argv) > 1 and argv[0] in ("add", "edit"):
            self.texts.append(argv[-1])  # so that `list` can be read even after a wrong turn
        was, second = self.tree(), None
        other = f"meanwhile {len(self.texts)}"  # two notes with the same text can't be told apart
        if at := step.get("at once"):
            ran, second = both(self.main, argv, ["add", other], at, on, self.root)
            self.did["two at once"] += 1
        else:
            ran = run(self.main, argv, on, self.root, cut)
        if ran.code == 0:
            ran = ran._replace(cut=False)  # it did without what was cut
        self.log.append(f"{on}$ notes {' '.join(map(ascii, argv))}  {cut or ''}{'& add' if at else ''}"
                        f"\n{ran.out}{ran.err}[{ran.code}]")  # fmt: skip
        if ran.code == OUTSIDE:
            self.fail("outside", argv[0], ran.err)
            return False
        if second:
            self.texts.append(other)
        now, before = self.look(on), self.devices[on]
        if now is None:
            return False
        if second:
            number = numbers(second.out)[-1:]
            if second.code or not number or now.pop(number[0], ("",))[0] != other:
                self.fail("race", f"add during {argv[0]}", f"{second} left {now}")
            else:
                before = {n: s for n, s in before.items() if n != number[0]}
        self.other_files(on, argv, ran, was, landed=ran.cut)
        after = self.judge(on, argv, ran, before, now)
        if second and number and number[0] not in after:
            after[number[0]] = self.new(other)
        self.devices[on] = after
        if argv[0] == "export" and argv[1] not in was and ran.cut:
            self.cut_export(argv[1], after)
        elif argv[0] == "export" and argv[1] not in was and (self.root / argv[1]).exists():
            kept = {n: s for n, s in after.items() if not s.trashed}
            if second and numbers(ran.out) == [len(kept) - 1]:
                kept.pop(number[0], None)
            self.files[argv[1]] = kept
            self.out |= {(on, s.text) for s in kept.values()}
            self.devices[on] = {
                n: replace(s, between=s.between or n in kept) for n, s in after.items()
            }
        if any("needless copy" in name for name in self.failed):
            return False  # a copy that shouldn't be there meets another note's number later
        if ran.cut:
            self.did[
                f"{cut[0]} {'while writing' if isinstance(cut[1], str) else 'between files'}"
            ] += 1
            return step.get("left", False) or self.step({"on": on, "run": argv})
        return True

    def cut_export(self, name: str, notes: Device) -> None:
        """What a cut export leaves is whole or not there. It is taken away, so one failure doesn't
        cause the next."""
        if not (self.root / name).exists():
            return
        (self.root / "C").mkdir(exist_ok=True)
        run(self.main, ["merge", name], "C", self.root)
        out = run(self.main, ["list"], "C", self.root).out
        if any(f": {s.text}\n" not in out for s in notes.values() if not s.trashed):
            self.fail("cut", "export: half a file", out)
        shutil.rmtree(self.root / "C")
        (self.root / name).unlink()

    def other_files(self, on: str, argv: list[str], ran: Ran, was: dict, landed: bool) -> None:
        """Nothing changes but this device's notes and the file an export names."""
        home = "A/.notes/" if on == "A" else "B/notes/"
        now = self.tree()
        for name in sorted(was.keys() | now.keys()):
            if was.get(name) == now.get(name) or name.startswith(home):
                continue
            if name.startswith(("A/", "B/")):
                self.fail("wrong", f"{argv[0]}: the other device", f"{name} changed")
            elif name in self.files:
                which = "the file it names" if name == argv[-1] else "another export"
                if name == argv[-1].replace(".json", ".new") != argv[-1]:
                    which = "the .new file beside it"
                self.fail("lost", f"{argv[0]}: writes over {which}", f"{name} changed")
                del self.files[name]
                (self.root / name).unlink(missing_ok=True)
            elif name in was:
                continue  # what an earlier cut left, which nobody named
            elif argv[0] != "export" or name != argv[1]:
                if not landed:
                    self.fail("wrong", f"{argv[0]}: made another file", name)
            elif ran.code > 0:
                self.fail("changed", "export", f"said {ran.err!r} but {name} is there")

    def judge(self, on: str, argv: list[str], ran: Ran, before: Device, now: dict) -> Device:
        """Check one command against the device before it, and give the device after it."""
        command, killed = argv[0], ran.cut and ran.code < 0
        same = {n: (s.text, s.trashed) for n, s in before.items()} == now
        text = argv[-1] if command in ("add", "edit") else ""
        number = int(argv[1]) if command in ("edit", "rm", "restore") else 0
        note = before.get(number)
        reason = {
            "add": not text.strip(),
            "edit": note is None or note.trashed or not text.strip(),
            "rm": note is None or note.trashed,
            "restore": note is None or not note.trashed,
            "export": argv[-1] in self.files,
            "merge": argv[-1] not in self.files,
        }[command]
        if "Traceback" in ran.err or (ran.code and not killed and not ran.err.strip()):
            self.fail("stuck", f"{command}: no plain message", ran.err[-300:], text)
        elif ran.code > 0 and not reason and not ran.cut:
            self.fail("refused", command, ran.err, text)
        elif ran.code == 0 and reason:
            self.fail("wrong", f"{command}: should have refused", ran.out, text)
        if ran.code > 0 or (killed and same):
            if not same:
                self.fail("changed", command, f"said {ran.err!r}, now {now}", text)
            return self.adopt(before, now, {})
        if command == "merge":
            return self.merged(
                on, before, now, self.files.get(argv[1], {}), None if killed else ran.out
            )
        self.did[command] += not killed
        want = dict(before)
        if command == "add":
            number = next((n for n in now if n not in before), 0)
        if command == "add" or (command == "edit" and not (note and note.text == text)):
            want[number] = self.new(text)
            if command == "edit" and note:
                want[number] = replace(
                    want[number],
                    seen=want[number].seen | note.seen,
                    last=note.last,
                    between=note.between,
                )
        elif command in ("rm", "restore") and note:
            want[number] = replace(note, trashed=command == "rm")
        count = sum(not s.trashed for s in want.values())
        if not killed and numbers(ran.out) != [count if command == "export" else number]:
            self.fail("wrong", f"{command}: says another number", ran.out)
        for n in sorted(want.keys() | now.keys()):
            if (s := want.get(n)) is None or (s.text, s.trashed) != now.get(n):
                left = {t for t, _ in now.values()}
                gone = n in before and n != number and before[n].text not in left
                self.fail("lost" if gone or (n == number and command in ("rm", "restore") and n not in now)
                          else "wrong", command, f"note {n}: wanted {s}, now {now.get(n)}", text)  # fmt: skip
        return self.adopt(before, now, want)

    def merged(self, on: str, before: Device, now: dict, file: Device, out: str | None) -> Device:
        want, new, may_name, optional = dict(before), {}, set(), Counter()
        shown = {t for t, _ in now.values()}
        for n, theirs in file.items():
            mine = before.get(n)
            how = self.relation(mine, theirs)
            self.did[f"merge {how}"] += 1
            theirs = replace(theirs, last=theirs.id, between=False)
            new[theirs.text] = theirs
            exported = mine and (on, mine.text) in self.out and how not in ("new", "same")
            where = f"merge: {how}" + (", mine exported since" if exported else "")
            texts = (theirs.text, mine.text if mine else "")
            binned = mine and mine.trashed and how in ("newer", "both changed")
            if binned:
                may_name.add(n)
                optional[theirs.text] += 1
                if theirs.text not in shown and out is not None and n not in numbers(out):
                    self.fail(
                        "hidden",
                        "merge: new text, mine in the trash",
                        f"{theirs.text!r}: {out!r}",
                        *texts,
                    )
            elif how == "new" or how == "both changed":
                may_name.add(n)
                optional[theirs.text] += 1
                if now.get(n) == (theirs.text, False):
                    want.setdefault(n, theirs)
                if theirs.text not in shown:
                    self.fail("lost", f"{where}, theirs gone", f"{theirs.text!r}: {out!r}", *texts)
            elif how in ("again", "older"):
                want[n] = replace(before[n], last=theirs.id, between=False)
                may_name.add(n)
                if mine and theirs.id not in mine.seen:
                    optional[theirs.text] += 1  # both typed the same; a copy does no harm
            elif mine and how == "newer":
                want[n] = replace(theirs, seen=mine.seen | theirs.seen)
            if mine and n in now:
                if how == "both changed" and not binned:
                    want[n] = replace(
                        mine, seen=mine.seen | theirs.seen, last=theirs.id, between=False
                    )
                if now[n] != (want[n].text, want[n].trashed):
                    kept = now[n][0] == mine.text
                    promise = "hidden" if kept else "lost"
                    if kept and theirs.text in {s.text for k, s in before.items() if k != n}:
                        continue  # it came in under another number, by an earlier copy
                    self.fail(promise, where, f"note {n}: {mine.text!r} "
                              f"and {theirs.text!r} became {now[n]}: {out!r}", *texts)  # fmt: skip
        for n, slot in before.items():
            if n not in now or (n not in file and now[n] != (slot.text, slot.trashed)):
                self.fail(
                    "lost",
                    "merge: a note not in it" if n not in file else "merge: note gone",
                    f"{n}",
                )
        extra = Counter(t for n, (t, _) in now.items() if n not in before)
        if surplus := extra - optional:
            n = next((n for n, s in file.items() if s.text in surplus), 0)
            how = self.relation(before.get(n), file[n]) if n else "not in it"
            if n in before and before[n].between:
                how += ", exported in between"
            self.fail("wrong", f"merge: needless copy: {how}", f"{surplus}", *surplus)
        for n, copy in re.findall(
            r"note (\d+) changed on both sides; theirs is now (\d+)", out or ""
        ):
            if int(n) in file and now.get(int(copy), ("",))[0] != file[int(n)].text:
                self.fail("wrong", "merge: says the copy is elsewhere", out or "")
        changed = {n for n in now if n not in before or now[n][0] != before[n].text}
        if out is not None and not changed <= set(numbers(out)) <= changed | may_name:
            self.fail("wrong", "merge: says other numbers", f"{out!r} but changed {changed}")
        after = self.adopt(before, now, want, new)
        for n in file.keys() & after.keys() - before.keys():  # it may have met a copy made just now
            after[n] = replace(after[n], last=file[n].id, seen=after[n].seen | file[n].seen)
        return after

    def relation(self, mine: Slot | None, theirs: Slot) -> str:
        if mine is None:
            return "new"
        if mine.id == theirs.id or mine.text == theirs.text:
            return "same"
        agreed = max(mine.seen & theirs.seen, default=None)
        if agreed is not None and self.texts[agreed] == mine.text and theirs.id not in mine.seen:
            return "newer"  # this side came back to what they agreed on
        since = {self.texts[i] for i in mine.seen if agreed is None or i >= agreed}
        if theirs.id == mine.last or (theirs.id not in mine.seen and theirs.text in since):
            return "again"  # nothing new on that side since they last agreed
        if theirs.id in mine.seen:
            return "older"
        return "newer" if mine.id in theirs.seen else "both changed"

    def adopt(
        self, before: Device, now: dict, want: Device, new: dict[str, Slot] | None = None
    ) -> Device:
        """Go on from what the app really shows, so one failure doesn't cause the next."""
        after = {}
        for n, (text, trashed) in now.items():
            slot = next((s for s in (want.get(n), before.get(n), (new or {}).get(text))
                         if s and s.text == text), None) or self.new(text)  # fmt: skip
            seen = slot.seen | (before[n].seen if n in before else frozenset())
            after[n] = replace(slot, trashed=trashed, seen=seen)
        return after


def numbers(out: str) -> list[int]:
    return [int(n) for n in re.findall(r"\b\d+\b", out)]


def parse(out: str, texts: list[str]) -> list[tuple[int, str]] | None:
    """`3: text` for each note. A text may have line breaks, so known texts are tried first."""
    if out == "nothing here\n":
        return []
    notes, rest = [], out
    while rest:
        if not (found := re.match(r"(\d+): ", rest)):
            return None
        rest = rest[found.end() :]
        text = next((t for t in texts if rest.startswith(t + "\n")), rest.split("\n")[0])
        notes.append((int(found[1]), text))
        rest = rest[len(text) + 1 :]
    return notes


def play(main: Main, case: list[dict]) -> Player:
    with tempfile.TemporaryDirectory(prefix="notes-fuzz-") as folder:
        player = Player(main, Path(folder).resolve())
        CLOCK["days"] = 0
        for step in case:
            if not player.step(step):
                break
        return player


def smallest(main: Main, case: list[dict], name: str) -> tuple[str, list[dict]]:
    """Leave out all that `name` doesn't need, one step at a time, then the cut and the odd text.

    Hypothesis shrinks its own choices, which took 30 seconds a failure and left steps in."""
    again = True
    while again:
        again = False
        for i in reversed(range(len(case))):
            bare = {k: v for k, v in case[i].items() if k not in ("cut", "left", "at once")}
            for less in ([], [bare]):
                shorter = case[:i] + less + case[i + 1 :]
                if shorter != case and name in play(main, shorter).failed:
                    case, again = shorter, True
                    break
    plain = [
        {**s, "run": [f"plain {len(a)}" if a in ODD else a for a in s["run"]]} if "run" in s else s
        for s in case
    ]
    base = ": ".join(part for part in name.split(": ") if part not in ODD.values())
    if base != name and base in play(main, plain).failed:
        return base, plain  # an ordinary text fails the same way
    return name, case
