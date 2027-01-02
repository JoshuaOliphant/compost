# The stop guard

Step 9's list of allowed stops, plus any stop the parent's Run contract adds, is the whole list.
This is how compost's Stop hook enforces it.

compost's Stop hook holds you to that list during an implement run: when your last message waits
on the user for anything else, Jev flags it and the hook sends you back to post a ruling and
continue. The run ends when `compost:finish` loads, or `compost:pause` once the user has sent a
message during the run and hasn't left since; a pause you start on your own leaves the guard on, so stop only for the
list (resuming loads implement again, which starts a new run). A turn answering a message the
user typed may wait on them. So may a [short path](short-path.md) whose user is there: a line of your
own that starts `Attended short path:` turns the guard and the red stop off for that run, until a line
that starts `Unattended short path:` turns them back on. It counts only when it opens your first words after
implement loads, when the prompt that led to the load was the user's, or after the user writes again.
Print it again when you load implement again by yourself while they are there. After the second line only a
new message of theirs opens it. Once the red stop has sent the run back, the line no longer turns
the red stop off. A `claude -p` or Agent SDK message with no record of who sent it is not the
user's, and one that comes later takes the line back; a subagent's report doesn't. The line never counts in a run on
several issues: once `compost:sift` loads, or `frontier.py issues` lists a parent's sub-issues, it is worth nothing
until `compost:finish` has loaded and the user has written again. The hook can't tell a scheduled task whose app
sends the prompt as if they typed it, so never print it there. When `compost:finish` loads mid-run (the user asked for the PR
early), load `compost:implement` again before you go on, or the rest of the run is unguarded. The
hook sends a stop back once and lets the next one through, so it is a nudge, not a gate: keeping
to the list is still on you. A send-back from the [red stop](red-stop.md) doesn't use up that one nudge.

The hook learns the contract's extra stops from the block step 1 prints
([run contract](run-contract.md)), not from the tracker: it reads the first `Run contract stops:`
block in your own messages since implement last loaded, keeps only the stops that the first block in the whole
transcript (printed after the first implement load) also lists, so a reload can narrow the stops, never widen them,
and allows those stops beside step 9's. That ceiling holds for the whole session: a second parent implemented in the
same session keeps only the stops its contract shares with the first, so start a fresh session for it.
A block it can't read, or none at all, leaves it with step 9's list alone, so print the block
plain, at the start of a line, every time implement loads.
