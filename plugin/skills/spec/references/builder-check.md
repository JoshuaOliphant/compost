# Builder check

The author of a spec can't see its gaps: their own context fills every hole as they read. The
builder check hands the spec to a reader with none of that context, someone who has to plan the
build from the page alone, and asks what they would still need to know.

## Send it

Once the draft spec is written down (a file, or the issue body you are about to post), dispatch a
fresh `compost:spec-reader` subagent. Fresh means it has not seen this conversation: pass it the
spec and the facts file from step 1, which spares it rediscovering what you already read, and none
of your reasoning. Fill in the paths, with the branch or commit when the code to read isn't checked
out:

```
Plan how you would build the spec at [SPEC_PATH], working from the page alone. Its author is
unreachable: whatever the page does not say, you would have to guess.

The facts it rests on, with their sources, are at [FACTS_PATH]. Read the code it touches, at
[CHECKOUT], to check your guesses.

List only the questions you would need answered before you could plan the build with confidence:
the places where you would be guessing and a wrong guess would change what gets built. For each,
give the question, the spec line it concerns, and what changes in the plan depending on the
answer. Most important first.

Leave out anything the spec deliberately leaves to the builder, anything you could settle
yourself without regret, and comments on wording or format.

If nothing that matters is left, reply "nothing important left".
```

## When it also stands in for the early critique

A spec on the migrate or can't-undo rung whose interview was skipped gets one reader, not two
([early critique](early-critique.md#no-interview-to-come)). Add this to the prompt, before "Leave
out":

```
Then attack it. Report contradictions between its parts; premises the code does not back; decisions
it makes silently; actors, callers or other writers of the same data it leaves out; numbers or
behavior that break a real limit in the code or the platform. For each, give the spec line, the
evidence, and what should change. Rank these with the questions, most damaging first.
```

## Sort what comes back

Each question lands in one of three piles:

- **Already answered.** The spec or the interview settled it, but the builder couldn't find it.
  The answer is in your head or the conversation, not on the page: fold it into the spec where the
  builder looked for it.
- **Minor.** A wrong guess would cost little, or there is an obvious conservative reading. Settle
  it, put the decision in the spec, and add it to the refined prompt as an `(assumed)` bullet
  ([refine-prompt](refine-prompt.md)) so the user can overturn it.
- **Theirs.** A decision that changes what gets built and that only the user can make. Add it to
  the open questions, quoting the spec line, in the format in [questions](questions.md).

Re-run the check after a pile of fixes only if they changed the spec's shape; a few folded-in
sentences don't need a second reader. "Nothing important left" is a fine result; say so.

## No such subagent

Without `compost:spec-reader`, as in another harness, use the plainest fresh read-only subagent
there is. With no subagent tool, do the check yourself. Read the spec top to bottom as that builder
would, pretending the interview never happened, and write down every place you would have to guess.
Then sort them the same way.
