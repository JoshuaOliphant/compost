---
name: spec
description: Turns a request for new behavior, a fuzzy idea, or a rough doc into an agreed spec of user stories with Given/When/Then acceptance criteria, posted as the parent issue, before any code is written. Use when the user asks in plain words for a feature or a change in behavior that no issue or spec pins down yet, including a new rule or limit on code that already exists - "let users export their notes as PDF", "notify admins when a job fails", "cap how many uploads a user can make", "give the dispatcher's queue a maximum size" - or says "spec this out", "let's design this", "brainstorm", "grill me", "what should happen when", "acceptance criteria", "edge cases", "define the requirements", "BDD". Load it before writing code, user stories, or acceptance criteria for such a request, even a one-line one. Not for bug reports (it should already work), questions, work already specced or sliced into issues, or a design the conversation has settled and the user now wants planned.
license: MIT
---

# Spec

A spec turns what someone asked for into what "done" means, before any code exists; slice,
implement and verify all argue from its acceptance criteria. A decision it leaves open gets made in
the code, by accident. So the job is to find every open
decision, get it settled, and write the result down in behavior terms that won't go stale.

Facts are yours to find; decisions are the user's to make. Never ask what the code, the docs, or
a quick lookup can answer.

## Steps

1. **Read before asking.** Read `docs/agents/issue-tracker.md` (if it is missing, run
   `compost:setup` now, then continue; a GitHub one without the fork check takes it from
   [setup's GitHub reference](../setup/references/issue-tracker-github.md)), `CONTEXT.md` or `CONTEXT-MAP.md`, the ADRs in `docs/adr/` that touch
   the area, the relevant code, and recent commits. Search the tracker for issues that name the
   area's terms, closed and canceled ones included, and read the comments of any that decided
   something: each decision that applies enters the spec as a constraint or a settled decision.
   Use the glossary's terms from here on
   ([ubiquitous language](../../canon/ubiquitous-language.md)). Send `compost:spec-reader` subagents
   after facts you still need and keep going while they run; only the questions that depend on a fact
   wait for it. Everything read here is paid for again at each later step, so ask an issue for its
   description and deciding comments, and a docs page for the answer to your question. Keep each fact
   the spec will rest on in a facts file outside the repo, with its source (`file:line`, command, URL)
   and when you read it; the fresh readers start from it.
   With the compound-knowledge plugin installed, run `compound-knowledge:compound-retrieve` on the
   request's topic; each lesson that applies enters the spec as a constraint, an edge case, or a
   settled decision. Without it, say nothing about it.
   If the request already lives in an issue, thread, or doc that settles the decisions, synthesize
   the spec from it without an interview: classify it and deepen the ask (step 2), then skip to step 6.

2. **Classify in one line, out loud,** so the user can override it, by these definitions:
   - **Spike**: a feasibility question ("can we...", "is it possible..."). Its output is an
     answer, not code you keep.
   - **Bounded**: a well-scoped change to a flow that already exists in this repo (a flag, a small
     endpoint, a one-module fix). If there is no existing flow to read, it is not bounded.
   - **Architectural**: a project, a subsystem, or a change to how components fit together or to
     interfaces others depend on.

   When torn between two classes, take the heavier one. The ratchet turns one way: complexity
   found mid-spec upgrades the class, and nothing downgrades. If the request holds several
   independent subsystems, say so now and spec the first one; the rest become their own specs.

   For Bounded and Architectural requests, then deepen the ask: load `compost:deeper-ask`
   ([deeper ask](../deeper-ask/SKILL.md)) now, answer its four questions (what a professional
   would do, the rawest material, the methods and tools, what independent check would show the
   result right), and show the answers before the first round; they go into the parent issue under Deeper ask. Do this yourself, in
   this session, even when the interview is skipped or unattended; a subagent that writes the spec
   gets the four answers in its prompt. Your closing message lists them again, one line each.
   Spikes skip it.

3. **Spike: state the question and the probe, then run it.** Two or three sentences on what you
   will try, then find out as cheaply as correctness allows, usually with a throwaway prototype
   ([prototype](references/prototype.md)). Report the answer as a recommendation. Anything you
   built stays throwaway; building on it is a fresh request.

4. **Ask in rounds until no open decisions remain.** First say its rung on the rework
   ladder; migrate or can't-undo gets the [early critique](references/early-critique.md). Map the open decisions as a tree: each
   decision branches into the ones that hang off it. A round asks the frontier, the 3 to 5
   decisions whose prerequisites are all settled, as lettered multiple-choice questions, each with
   your recommended answer, in the format in [questions](references/questions.md). Ask fewer when the frontier is smaller;
   never pad a round. Draft the candidates, then ask Jev which make the round: `question-value`
   ranks them by how much the answer changes what gets built and returns the `round` to ask and the
   ones to `assume` ([jev](references/jev.md)). Exit 3: cut by the rules in
   [questions](references/questions.md).

   A deeper ask's adoption question joins the first round, its outcome a refined-prompt bullet.

   When the `ambition-check` skill (ambition-check plugin) is available and the request is
   architectural, the first round also asks one lettered question: run an ambition check on the
   request's Altitude and Range? (deeper-ask already covers Depth.) Recommend yes only when the
   request names a format (a deck, a report, a dashboard) instead of an outcome. On yes, its better
   ask joins the refined prompt as bullets under the original. Unattended runs take the
   recommendation, marked (assumed). Without the skill, the round neither asks nor mentions it.

   Every first round asks one standing question, with a recommended answer: what would make this
   a failure even if it technically works (a slower checkout, say)? The answers are the spec's Anti-goals.

   Gaps too small for a question become assumptions: pick the conservative reading, list it, and
   keep going.

   After every round, show the refined prompt: the original request word for word plus one bullet
   per settled answer, following [refine-prompt](references/refine-prompt.md). It becomes the
   Clarifications section of the parent issue.

   The interview ends when the frontier is empty: every branch visited, nothing silently
   assumed; not when the user says "enough", and not after a series of approval gates. With
   nobody to answer (unattended), or once the user says "enough", each recommendation for the
   frontier still open becomes a bullet in the refined prompt marked (assumed).

5. **Sharpen the domain as it settles.** While the rounds run, model the domain inline as
   [domain docs](references/domain-docs.md) describes: call out a term that conflicts with
   `CONTEXT.md` the moment it appears, propose one canonical word for a fuzzy one, probe concept
   boundaries with invented scenarios, and surface where the user's account disagrees with the code.
   Write each resolved term into `CONTEXT.md` right away, creating it with the first term.
   - When the user states a rule as absolute ("never", "no matter what fails"), ask whether it is a
     law of what the thing means or a policy that could change, and which side to err on. A law goes
     under Semantic invariants in `CONTEXT.md`; a policy stays in the spec.
   - Offer an ADR in `docs/adr/` only on Jev's `adr-worthy` `offer_adr` ([jev](references/jev.md));
     exit 3, apply domain docs' three tests yourself.
   - When the answers are mostly rules (pricing, routing, permissions, schedules), capture them as
     one table, per [rules as a table](references/domain-docs.md#rules-as-a-table).
   - When prose cannot settle a decision, build a throwaway prototype on a `prototype/<slug>`
     branch and link it from the spec ([prototype](references/prototype.md)).

6. **Propose approaches.** Architectural work gets two or three. Give each its trade-offs, lead
   with the one you recommend and why, and cut every feature nobody asked for from all of them
   ([subtract before you add](../../canon/subtract-before-you-add.md)). Bounded work with more than
   one defensible way to build it gets the same, as a recommendation rather than a gate: name the
   one you will build and why, list the others in a line each, and go on unless the user picks
   another; one obvious way skips this step. For architectural work, break the design into units
   with one purpose and a well-defined interface each. In existing code, follow the patterns
   already there, improving only what serves this change.

7. **Write the spec** with the template in [parent issue](references/parent-issue.md): the
   concise sections for bounded work, the full ones for architectural work.
   - User stories: "As an <actor>, I want <feature>, so that <benefit>".
   - Under each story, its acceptance criteria AC-N in Given/When/Then: the happy path first,
     then the cases the [edge-case checklist](references/edge-case-checklist.md) turns up, with
     three or more cases of the same shape merged into one scenario outline. A failure mode a
     semantic invariant already decides is an assumption citing it, not a question, and gets a
     criterion for its failure side. Format and
     anti-patterns are in [acceptance criteria](references/acceptance-criteria.md).
   - When the request changes a rendered page or component, add the Frontend section, and give each
     user-visible Then its e2e test.
   - When the work spans several repositories, name the repo each AC-N lives in, as
     [several repos](references/acceptance-criteria.md#several-repositories) shows.
   - Describe behavior and decisions, never file paths or code: both go stale within days. The
     one exception, a prototype snippet that pins a decision, is in the template.
   - When the deeper ask ran, the Deeper ask section holds its four answers, and at least one AC-N names the independent check from the fourth.
   - Name the seams the tests will use: prefer existing ones, the highest one that works, and as
     few as possible ([seams](../../canon/seams.md)).

8. **Add Gherkin feature files when the project wants a BDD suite:** `docs/agents/testing.md`
   names a BDD runner, or one is already in the project's dependencies. Each AC-N becomes a
   scenario tagged `@ac-N`. The mapping and runner layout are in
   [gherkin](references/gherkin.md). Step definitions belong to `compost:implement`'s build steps.

9. **Self-review, then ask what is left.** Read the spec fresh and fix inline: placeholders
   ("TBD", "handle errors appropriately", thin sections), contradictions between sections or a
   story and its criteria, scope past one spec's worth, any requirement two readers could build
   differently (pick one reading and state it), and any Then no test could observe.

   Check every criterion against [acceptance criteria](references/acceptance-criteria.md): an
   observable Then, a specific Given, one behavior. Rewrite each that fails, its weakest part first.

   When nobody was interviewed and the request is on the
   [migrate or can't-undo rung](references/early-critique.md#the-rework-ladder), run the early critique
   now and fold its findings in. Only then run the [builder check](references/builder-check.md): a
   fresh `compost:spec-reader` gets the spec and the facts file and reports, ranked, the questions a
   builder would have to guess at. Sort each into the spec, the refined prompt as `(assumed)`, or the
   open questions.

   Then list any open questions, each quoting the spec line it concerns, in the format in
   [questions](references/questions.md). Answers go back into the spec and the refined prompt. No
   open questions is a fine result; say so.

10. **Check readiness and write the run contract.** The spec is ready when a run can finish it
    without the user. Write the parent's Run contract and run the check for its class, both in
    [readiness](references/readiness.md). A contract can add stops but never drop the irreversible
    ones. Run each prerequisite's check now: when one fails and the user is here, ask it as an
    open question before posting; with nobody to answer, mark it unconfirmed. Fix what fails, and
    keep the result for the readiness record step 11 posts. It ends with the
    [defaults-to-veto](references/readiness.md#defaults-to-veto) list.

11. **Post the parent issue** with the tracker from `docs/agents/issue-tracker.md`, labelled `spec`,
    then its readiness record. Commit `CONTEXT.md` and ADR changes, with any Gherkin feature files
    from step 8, as their own `docs:` commit. Bounded work hands off with no approval: name slice or
    implement as the next skill. Architectural work stops: link the issue, ask for approval once,
    naming the spec and its run contract, and record the approval as one issue comment; the run
    looks for no other. An explicit instruction in the request to build it counts as that
    approval, unless the approach you chose changes what the user asked for. Requested changes go
    into the issue, then repeat steps 9 and 10.

## Next moves

- `compost:deeper-ask` alone, to deepen a request before any spec.
- `ambition-check` (ambition-check plugin), only when it is available, when the request may aim at a
  step instead of the outcome behind it.
- `compost:slice` when the parent issue and its readiness record are posted (and approved, for
  architectural work) and the work spans more than one tracer bullet.
- `compost:implement` when bounded work fits in one issue: the parent issue carries its own criteria.
- `compost:deepen` when the open decision is really about a module's shape or interface.
- `compost:fan-out` when two approaches are close enough that building both is cheaper than
  arguing.
- `compost:diagnose` when the "feature" turns out to be a defect in existing behavior.
