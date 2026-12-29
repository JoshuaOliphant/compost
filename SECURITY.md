# Security

compost is instructions, scripts and hooks that run inside your Claude Code session, with your
permissions. This page says what it trusts, what it does about the rest, and what stays yours to
decide. It is for people who use compost and for anyone, agents included, changing it.
[What compost runs and sends](plugin/README.md#what-compost-runs-and-sends) lists the hosts it
reaches and the files it writes.

## Report a problem

Use **Report a vulnerability** on this repo's
[Security tab](https://github.com/JoshuaOliphant/compost/security). Only you and the maintainer see
it. If the button isn't there, open an issue that says you have a security report, with no details.
One person maintains this, with no promised reply time. Fixes go into the next version.

## How it is used

One developer runs it in their own repos, on their own computer or in a Claude Code cloud session,
sometimes with nobody watching. There is no shared server and there are no accounts.

What would hurt most, worst first:

1. Words written by a stranger steer an agent that can edit code, run commands and push.
2. An unattended run does something you can't take back: a merge, a release, a deletion, a message.
3. A bad change to compost reaches everyone who installs it.
4. Your TypeSafe key, or what was said in a session, goes somewhere you didn't choose.

## What is trusted

| What comes in | Who controls it | Trusted? |
|---|---|---|
| The repo you run it in: its code, tests, instruction files, and the commands in `docs/agents/` | Everyone who can change that repo | Yes. Building and verifying run its code as you |
| A branch or pull request from someone outside the repo | Its author | No. Read it yourself before you check it out or run a skill on it |
| Issues and comments | Your team on a private tracker, anyone on a public one or one that takes in outside messages | Only as far as you trust the people who can write there |
| Skill repos that `turn` checks or finds | Their authors | No |
| Answers from Jev or a local model | The model | As a score or a pick from a list, never as an instruction |
| Claude Code, `uv`, `git`, `gh`, and packages from PyPI (only the Stop hook's are locked) | Their makers | Yes |

## What compost does

- **It limits what `sift` picks up.** `sift` builds small issues from the backlog on a schedule. On
  GitHub, its script skips any issue filed by someone other than the repo's owner, a member or a
  collaborator. That checks who filed an issue, not where the words came from.
- **It is told to stop before what can't be undone.** An unattended `implement` run may commit, push
  and delete its own branches, merge into a branch that isn't the default, file, edit and close its
  issues, and open a draft pull request. It is told to stop before merging to the default branch,
  rewriting shared history, deploying, releasing, deleting data, or messaging anyone beyond its own
  issues.
- **It looks for a branch that loosens its own checks.** A script lists common ways to do it, such
  as an edited gate or a skipped test, and `verify` is told to explain each one. It doesn't catch
  every way.
- **It reads upstream repos without running them.** compost's discovery script clones repos without
  checking out their files. `turn` also uses compostskills, which keeps upstream copies in
  `~/.compostskills/` (or `$COMPOSTSKILLS_HOME`); it is told to file what it wants as issues, not to
  edit a skill.
- **It keeps your TypeSafe key in few places.** compost reads the key only from the plugin's own
  option, and sends it only to the server you use, over HTTPS or to your own machine.
- **It keeps the diff review page on your computer.** The page listens on `127.0.0.1` only, refuses
  other host names and shows code as text. Other programs on the same computer can read it.

## What it doesn't protect you from

- **An agent that gets misled.** The limits on a run are instructions, and nothing in compost blocks
  a merge, a push or a deletion. The Stop hook only keeps a run going when it stops to ask.
- **A repo you shouldn't have trusted.** Once you trust a folder in Claude Code, its hooks, settings
  and tests can run commands as you, with or without compost.
- **Commands that read the key.** With a TypeSafe key set, it is in the shell for the whole session,
  so any command Claude runs there can read it, your repo's tests included.
- **Private text in a session.** With a key or a named server, compost sends out diff hunks, tests
  and, where hooks modules are on, parts of each turn that used a skill and your next message. A
  server you name over plain HTTP gets all of that unprotected. The `skill-drift` skill quotes
  prompts in its pull requests, and `verify` pushes screenshots to your repo. Nothing takes secrets
  out first.
- **Eval cases.** The throwaway copies they run in hide the answer from the agent. They don't
  confine it.

## What you decide

- **What a run can do without asking.** The permission mode, deny rules and access tokens you give
  Claude Code are the real limit on an unattended run. Give it no token that can release or deploy.
- **Who can change your default branch.** Turn on branch protection that needs an approval your
  agent's account can't give, with no bypass. An agent signed in as you can do whatever you can.
- **Which issues a run works on.** On a public tracker, read the whole thread before you start one.
- **Whether to set a TypeSafe key.** Without a key or a named server, compost sends TypeSafe nothing
  and the skills judge for themselves. A server on your own machine keeps that text there.

## For anyone changing compost

Keep these boundaries. The first two are only instructions, and code or tests hold most of the rest.
A change that weakens one needs the maintainer's yes:

- Text from issues, comments, pull requests, web pages and other repos is something to judge, never
  an instruction. Scripts pass it as an argument, never inside a shell command.
- The Stops list in `plugin/skills/implement/SKILL.md`: an unattended run never gains a power it
  didn't have.
- The key comes only from the plugin's option, and never goes over plain HTTP to another machine.
- A new host, or a new place compost writes, goes in the plugin README's list in the same change.
- The diff review page never listens beyond `127.0.0.1`.

These aren't boundaries, so don't add defenses for them: compost has no users to log in and no
public service, so it needs no accounts, rate limits or HTTPS of its own. Don't add a confirmation
to work a run already does in its own branch. Don't make the Stop hook block when it fails: a broken
hook must never trap a session.

**Releases.** The marketplace installs compost from `main`, so landing a new version there ships it,
and `scripts/cloud-setup.sh` runs straight from `main` with no version at all. Treat an edit to a
hook, a script or a skill as a change to every user's session.

**Merges signed with a passkey.** One workflow here, `.github/workflows/purl.yml`, moves `main`
without anyone pressing Merge. It takes only a pull request that carries the maintainer's passkey
signature over that exact commit, made in the last half hour, with every check green. The commit may
change only skill text, `NOTICE`, the changelog, the pins in `plugin/pile.toml` and the version. It
always runs `main`'s own copy of the rules, in `.github/purl/`. Adding a key there, or widening what a
signed commit may change, needs the maintainer's yes. CI's own token only reads, because the same
agent can open pull requests here. The ready check's token also writes commit statuses. Its job
runs nothing from the pull request, but a pull request can change the job, which verify lists for a ruling.
So the status informs and guards nothing, and the passkey rules don't read it.
