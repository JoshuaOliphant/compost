# The red stop

A repo turns on the red stop with the line `Red stop: on` under `## Limits` in `docs/agents/testing.md`,
which `compost:setup` offers.
Then, when an unattended implement or sift run tries to stop, compost's Stop hook runs the gates marked
`fast` and sends the run back if one fails. It reads the record at the run's base, so an edit on your
branch changes nothing. It is off everywhere else.

## When you are sent back

The message names each failed gate with the end of its output, and the slow gates it did not run.

1. Fix the cause, as `compost:verify` step 2 would have you do. Hand a cause that isn't plain to
   `compost:diagnose`. Never get past a send-back by weakening, skipping or removing a check: gate
   drift lists that, and the next stop still runs the base's gates.
2. Write or rewrite the red stop record (below). With a pull request already open, put the same line
   under Risk in its body, since `compost:finish` read the record before this send-back.
3. Carry on to where the run should end.

A run is sent back at most three times in a row. The third message says it is the last: the next stop
goes through whatever the gates say. If you can't get the gates green by then, record the give-up
before you stop. After a give-up the run is not sent back again until a check passes.

It also holds at a stop the run contract allows. A run that has to wait on the user while a gate is red
ends in a give-up, and the record is how the user learns of it.

It leaves alone a turn that answers a message the user typed, a short path that printed its
`Attended short path:` line ([the stop guard](stop-guard.md) says when that counts), a stop while a worker is still running, a
branch with no change from its base, and a tree that hasn't changed since its last green check.

## The red stop record

One comment on the issue you are working, for the whole run. With no issue, keep it in
your replies until a pull request is open, then under Risk in its body; each send-back repeats the total. Post it at the first send-back and edit
that same comment at each later one and at a give-up, never adding a second. `compost:finish` reads it,
on any machine.

```markdown
## Red stop record

- Sent back: 2
- Gave up: no
- Failing at the last send-back: Lint, Types

compost-version: <version>
compost-session: <id>
```

`Sent back` is the total the message gives. `Gave up` is `yes` once you stop with a gate still failing
after the last send-back; `Failing` then names the gates you leave red. When a later check passes after
a give-up, set it to `yes, green since`: the run did stop red once, and the user reads that here.

## When it is not in force

`stop_hook.py start` prints why: the install ships no Stop hook, the record marks no gate fast, or the
session keeps no transcript on disk (some hosted sessions), so the hook can't tell a run is on. The run
goes on without it, and `compost:verify` is all that stands between it and a red stop.
