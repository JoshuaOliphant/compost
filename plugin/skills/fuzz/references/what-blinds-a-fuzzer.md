# What blinds a fuzzer

These come from two fuzzers. The first plays compostskills, a command line tool that keeps people's
edits. It played about 150,000 histories in silence and saw all nine bugs its author had planted. Then
a reviewer planted 13 it couldn't see, and a second reviewer three more. The other plays a 200-line
notebook: it saw all 42 of its author's, and missed 8 of the 15 that three reviewers planted. Each cause
below hid some of those bugs.

**What every history has in common**

- **They start empty.** No history had a file that an older version wrote. Keep one of each kind as it
  is today, start some histories from them, and never write them anew.
- **They last a second.** Move the app's clock between steps, or a trash that empties after 30 days
  never does.
- **They are small.** The fiftieth item and the very long text need a long start or an
  input of their own.
- **Edits never meet.** Changes scattered over a large input seldom collide. Put them near each other:
  one planted bug went from 4 in 1,500 histories to 72.
- **Inputs are too strange to judge.** When most made-up files are odd, every failure looks like the
  known trouble with odd files. Make most ordinary, and the odd ones rare.

**What the checks let through**

- **Known failures that share a name with new ones.** Skipping one skips everything with its name. "An
  export writes over another file" hid a bug that deleted every file in the folder.
- **Steps that do nothing.** A command that refuses every time breaks no promise. Count what each run
  did (each command working at least once, each kind of cut landing) and fail the run when one is
  missing.
- **Checks that look at nothing.** "Every shown change is right" passes when nothing is shown. Pair
  each check with its opposite: this should have been shown, and this step had no reason to refuse.
- **One excuse for everything.** If any warning excuses any loss, a warning about something else hides
  a real one. Tie the excuse to the thing it is about.
- **Asking the app what is right.** A check that uses the app's own parser agrees with its mistakes.
  Keep a small model of your own, and write down where you couldn't.

**Trusting what it says**

- **Many first failures are the fuzzer's.** Its model is stricter than the app ever promised. Do the
  steps by hand before you believe one.
- **One failure causes the next.** Go on from what the app now shows, or stop that history. Give every
  item a text of its own, or two that match by chance look like one that came back.
- **Cuts belong at every write.** Stop or kill the app at each file it touches in turn, then run the
  same step again. A cut at a random moment nearly always misses.
- **Shrinking eats the time.** Give it a limit past the end of the run. Dropping one step at a time was
  quicker than the library's own, and left less in.

**What to expect:** about 1,000 lines for the notebook and 2,000 for compostskills, most of it the
model. The build and its proof took an agent two to five hours.

## The Fuzzing section

For `docs/agents/testing.md`. Fill in what is in angle brackets, and say what this repo does
differently. For a second target, add its lines beside the first's.

````markdown
## Fuzzing

`<command>` makes up histories (sequences of steps) of <target>, plays each in a temporary folder, and after every step
checks what the app promises. The promises are in `<file>`.

- `<command> --minutes 10`: exit 0 nothing new, 1 something to file (in `<report>`), 2 the fuzzer
  failed or did too little, so the run says nothing about the app.
- `<command> --replay <case>`: plays one case and shows each step's output.
- `<command> --prove`: puts the bugs in `<file>` in, one at a time, and exits 2 when one goes unseen
  or no longer fits the code. Run it after changing the fuzzer, and add a bug whenever something got past it.
- `<folder>` keeps the smallest case of each failure, with its issue. An open one has to break, and
  isn't news. The pull request that fixes it marks it fixed, and from then on it has to pass.

**Proof:** <unfinished: what is missing | at <commit>, <n> bugs planted and <n> seen. <n> review rounds;
the last one missed <n>>.
**It can't see:** <what>.

### The weekly run

It needs no push access. First put every name that follows `Fuzz: ` in a file, one on a line: read the
titles, bodies and comments of the issues that are open or were turned down, not the fixed ones, in the
tracker that `docs/agents/issue-tracker.md` names, after its fork check if it has one. Then run
`<command> --minutes 10 --known <file>`, then `<command> --prove`.

- **A possible security weakness** (it runs code, writes outside the app's folders, or shows one
  person's data to another) comes before the rest: <file it in the private tracker, labelled
  ready-for-human | tell the user in the report, every week until it is fixed>. Never in a commit, a pull
  request or a public log. Its case joins the repo only after the fix is released.
- **Both exit 0:** say nothing.
- **The first exits 1:** for a new failure, play the case again from a new clone, then do the same
  steps by hand. File it only when the app is wrong, titled `Fuzz: <name>`, with the hand steps, what
  they printed, and the case. Another name for the same cause gets its own `Fuzz: <name>` line in that
  issue, or in a comment on it. At most three new issues a run, the costliest to a person first; name
  the others in the report. A known failure that is fixed, back, or breaks another way is a comment on
  its issue.
- **Either exits 2:** the fuzzer needs work, and a week without news proves nothing. A new failure that
  you repeated by hand still counts. What is wrong with the fuzzer shares one issue, titled `Fuzzer: `
  so that it isn't taken for a known failure.
````
