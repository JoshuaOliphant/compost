// ABOUTME: Compost's review workflow: Standards and Spec reviewers in parallel over a branch diff, or one reviewer on both for a small one.
// ABOUTME: Skeptics try to refute each blocker and major finding; survivors, refutations, and unjudged findings come back side by side.
export const meta = {
  name: 'review-changes',
  description: 'Review a branch along two axes, Standards and Spec (one reviewer on both for a small, non-structural diff), then have skeptics try to refute every blocker and major finding',
  whenToUse: 'compost:review is the normal entry point: it runs this workflow, runs the harness code review beside it, and works through the findings; call this directly only for the two axes alone. After verify passes on an issue, or whenever a branch or work-in-progress diff needs review, whatever its size. Pass {base, head, issue, spec, since, prior, skeptics, full, dir}, all optional: base defaults to the merge-base with the default branch, head to HEAD, issue to one found in the commits or branch name, spec (the issue text, fetched by the caller; scope then fetches nothing) to none, since (the head the last review round reviewed; reviewers then judge only what changed after it) and prior (the findings and rulings of that round, which reviewers and skeptics are told) to none, skeptics (votes per finding worth a skeptic) to 1, full (force separate Standards and Spec reviewers on a small diff) to false, dir (the checkout to review, which every agent is told to cd into) to wherever the agents start. A diff of 50 changed lines or fewer that the scope agent rates and finds not structural gets one reviewer covering both axes. A bare string is treated as base.',
  phases: [
    { title: 'Scope', detail: 'pin the base, the diff, the spec, and the standards sources; rank files by structural risk' },
    { title: 'Standards', detail: 'reviewer against instructions files, CONTEXT.md, ADRs, the canon, and the REVIEW.md checks the diff triggers (on a small diff, one light reviewer covers both axes here); skeptics refute each finding worth one' },
    { title: 'Spec', detail: 'reviewer against the issue AC-N and interfaces; skeptics refute each finding worth one' },
  ],
}

const input = typeof args === 'object' && args !== null ? args : { base: args }
const skepticsPerFinding = input.skeptics || 1
const head = input.head || 'HEAD'
// A caller holding the issue text (one whose tracker the lean scope agent cannot read, such as an MCP-only one) passes it in.
const givenSpec = typeof input.spec === 'string' && input.spec.trim() ? input.spec : ''
// The workflow runs the two axes and their skeptics; the harness's own code review is the caller's to run.
const NOT_RUN = ['harness code review: not part of this workflow; compost:review runs it beside this one on a diff that changes executable code']
const forceFull = Boolean(input.full)
// A session can start outside the repo under review (a cloud thread starts in /home/user), so the caller names the checkout.
const dir = typeof input.dir === 'string' ? input.dir.trim() : ''
const inDir = prompt => (dir ? `Run every command in \`${dir}\`: cd there first, since you may start in another checkout.\n\n${prompt}` : prompt)
// A re-review round names the head the last round reviewed (since) and that round's findings with their rulings (prior).
const since = typeof input.since === 'string' ? input.since.trim() : ''
const prior = typeof input.prior === 'string' ? input.prior.trim() : ''
// At or under this many changed lines, with no file rated structural, one reviewer covers both axes.
const LIGHT_MAX_CHANGED_LINES = 50

// The new-side lines a diff changed, per file: what tells a finding about this diff from one about code it left alone.
const CHANGED_SCHEMA = {
  type: 'array',
  description: 'For each changed file, the new-side line ranges its hunks cover, inclusive',
  items: {
    type: 'object',
    required: ['file', 'lines'],
    properties: {
      file: { type: 'string' },
      lines: { type: 'array', items: { type: 'array', items: { type: 'integer' }, minItems: 2, maxItems: 2 } },
    },
  },
}

const SCOPE_SCHEMA = {
  type: 'object',
  required: ['base', 'head', 'repo', 'diffCommand', 'shortstat', 'commits', 'files', 'standardsSources', 'spec'],
  properties: {
    repo: { type: 'string', description: 'The repository under review: owner/name from the origin remote, or the top-level directory name without one' },
    base: { type: 'string', description: 'Resolved commit SHA of the fixed point' },
    head: { type: 'string', description: 'Resolved commit SHA of the head under review' },
    diffCommand: { type: 'string' },
    shortstat: { type: 'string', description: 'The line git diff --shortstat prints, verbatim; empty when it could not be read' },
    commits: { type: 'array', items: { type: 'string' } },
    files: { type: 'array', items: { type: 'string' } },
    changed: CHANGED_SCHEMA,
    dirty: { type: 'boolean', description: 'True when git status --porcelain shows uncommitted edits to a changed file' },
    guide: {
      type: 'object',
      description: 'The review guide in force: the repo root REVIEW.md, or the defaults when it has none',
      required: ['source', 'minorCap'],
      properties: {
        source: { type: 'string', enum: ['REVIEW.md', 'defaults'] },
        minorCap: { type: 'integer', description: 'Most minor findings the whole review keeps' },
        failure: { type: 'string', description: "REVIEW.md's Failure section, verbatim; empty for the defaults" },
        skip: { type: 'string', description: "REVIEW.md's Skip section, verbatim; empty for the defaults" },
        checks: { type: 'string', description: "REVIEW.md's Checks section, verbatim; empty when it has none" },
        problem: { type: 'string', description: 'Why a REVIEW.md value could not be read; empty otherwise' },
      },
    },
    skipped: { type: 'array', items: { type: 'string' }, description: 'The changed files a skip rule of the guide covers' },
    triggers: {
      type: 'array',
      description: "One entry per check in the guide's Checks section: whether this diff trips its Trigger",
      items: {
        type: 'object',
        required: ['name', 'triggered', 'why'],
        properties: {
          name: { type: 'string', description: 'The check\'s bold name, as REVIEW.md writes it' },
          triggered: { type: 'boolean' },
          why: { type: 'string', description: 'The changed file and hunk that trips the trigger, or what the trigger needs that the diff lacks' },
        },
      },
    },
    delta: {
      type: 'object',
      description: 'Only when a since commit was given: the lines changed since the last round',
      required: ['used', 'since', 'changed'],
      properties: {
        used: { type: 'boolean', description: 'false when since does not resolve or is not an ancestor of the head' },
        since: { type: 'string', description: 'The resolved since SHA, or since as given when it did not resolve' },
        changed: CHANGED_SCHEMA,
        problem: { type: 'string', description: 'Why the delta was not used; empty otherwise' },
      },
    },
    standardsSources: { type: 'array', items: { type: 'string' } },
    spec: {
      type: 'object',
      required: ['found', 'source', 'id', 'text'],
      properties: {
        found: { type: 'boolean' },
        source: { type: 'string', description: 'Issue URL, issue id, or file path; empty when not found' },
        id: { type: 'string', description: 'The id of the issue fetched, exactly as the tracker writes it (42, bd-a1b2.3, group/project#12, or a local tracker issue file path as given); empty for a spec file found without an issue, or when not found' },
        text: { type: 'string', description: 'User stories, AC-N, and interfaces verbatim; empty when not found' },
        problem: { type: 'string', description: 'Why a given issue could not be fetched; empty otherwise' },
      },
    },
    problem: { type: 'string', description: 'Why scoping failed; empty on success' },
    risk: {
      type: 'object',
      description: 'Your structural risk rating of each changed file (step 4)',
      required: ['ranked', 'structural', 'files'],
      properties: {
        ranked: { type: 'boolean', description: 'false when you could not rate every changed file' },
        structural: { type: 'boolean' },
        files: {
          type: 'array',
          items: {
            type: 'object',
            required: ['file', 'score', 'structural'],
            properties: { file: { type: 'string' }, score: { type: 'number' }, structural: { type: 'boolean' } },
          },
        },
        problem: { type: 'string', description: 'Why a file could not be rated, when ranked is false' },
      },
    },
  },
}

// A reviewer that found nothing and one that looked at nothing both return no findings; this record tells them apart.
const CHECKED_SCHEMA = {
  type: 'array',
  description: 'What you checked: each rule read against the diff, each changed file opened, and on Spec one entry per AC-N. An entry without a file:line does not count; an AC-N with no line to cite is a finding whose claim names it instead.',
  items: {
    type: 'object',
    required: ['item', 'at'],
    properties: {
      item: { type: 'string', description: 'The rule, file, or AC-N checked, with your verdict on it' },
      at: { type: 'string', description: 'The file:line you read to check it' },
    },
  },
}

const FINDINGS_SCHEMA = {
  type: 'object',
  required: ['findings', 'checked'],
  properties: {
    checked: CHECKED_SCHEMA,
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['file', 'line', 'severity', 'claim', 'evidence'],
        properties: {
          file: { type: 'string' },
          line: { type: ['integer', 'null'], description: 'null when the finding is about something absent from the diff' },
          severity: {
            type: 'string',
            enum: ['blocker', 'major', 'minor', 'pre-existing'],
            description: 'pre-existing: a real bug at a line this diff did not change, recorded apart and never fixed on this branch',
          },
          claim: { type: 'string' },
          evidence: { type: 'string', description: 'The rule or AC-N quoted with its file, plus the code quoted at file:line' },
        },
      },
    },
  },
}

// A spec can span repositories, each built and reviewed on its own branch; an AC-N the spec places in another one is listed, not judged.
const ELSEWHERE_SCHEMA = {
  type: 'array',
  description: 'Each AC-N the spec itself places in another repository, so this diff cannot meet it. Leave out every AC-N the spec does not place elsewhere.',
  items: {
    type: 'object',
    required: ['ac', 'repo'],
    properties: {
      ac: { type: 'string', description: 'The AC-N, as the spec writes it' },
      repo: { type: 'string', description: 'The other repository, exactly as the spec names it where it places the AC-N' },
    },
  },
}

const SPEC_FINDINGS_SCHEMA = {
  ...FINDINGS_SCHEMA,
  properties: { ...FINDINGS_SCHEMA.properties, elsewhere: ELSEWHERE_SCHEMA },
}

function lightFindingsSchema(axisNames) {
  const item = FINDINGS_SCHEMA.properties.findings.items
  return {
    type: 'object',
    required: ['findings', 'checked'],
    properties: {
      findings: {
        type: 'array',
        items: {
          ...item,
          required: [...item.required, 'axis'],
          properties: { ...item.properties, axis: { type: 'string', enum: axisNames } },
        },
      },
      checked: {
        type: 'object',
        description: 'For each axis, what you checked on it',
        required: axisNames,
        properties: Object.fromEntries(axisNames.map(name => [name, CHECKED_SCHEMA])),
      },
      ...(axisNames.includes('Spec') ? { elsewhere: ELSEWHERE_SCHEMA } : {}),
    },
  }
}

const VERDICT_SCHEMA = {
  type: 'object',
  required: ['verdict', 'harm', 'introduced', 'severity', 'reason'],
  properties: {
    verdict: {
      enum: ['uphold', 'refute', 'unsure'],
      description: 'refute when the code does not behave as claimed, the harm the claim predicts does not happen, a claimed rule is not documented or not broken outright, or this prompt says it is refuted; unsure when you could not tell whether the claimed harm happens',
    },
    harm: {
      enum: ['reached', 'rule', 'none'],
      description: 'reached: the harm the claim predicts happens on a path you cite; rule: the rule the claim names exists at the base and the code breaks it outright; none: neither, even if you found a smaller defect the claim does not make. An uphold with none counts as a refute',
    },
    introduced: { type: 'boolean', description: 'false only when the claimed harm happens the same way at the base; true when the diff adds the path, caller, or input that reaches an older line, or adds a check that misses it' },
    severity: { enum: ['blocker', 'major', 'minor'], description: 'The severity the rubric gives the harm that happens, by its kind, not its likelihood; never above the reviewer\'s' },
    limit: { type: 'string', description: 'To lower a finding more than one step: the file:line of the guard, caller, or flow that caps the harm' },
    correction: { type: 'string', description: 'When the cited rule or AC-N is missing or misquoted: what the citation should be, or that none applies' },
    outsideSpec: { type: 'boolean', description: 'Spec findings only: true when the defect is real but the spec does not ask for it' },
    reason: { type: 'string', description: 'What you checked, with file:line, and what it showed' },
  },
}

const SMELL_BASELINE = `Smell baseline (Fowler, Refactoring ch. 3). Each is a judgement call, never a hard violation, and a documented repo standard overrides it:
- Mysterious Name: a name that does not reveal what it does or holds.
- Duplicated Code: the same logic shape in more than one hunk or file of the change.
- Feature Envy: a function reaching into another object's data more than its own.
- Data Clumps: the same few fields or params travelling together.
- Primitive Obsession: a primitive standing in for a domain concept that deserves a type.
- Repeated Switches: the same switch or if-cascade on the same type recurring.
- Shotgun Surgery: one logical change forcing scattered edits across many files.
- Divergent Change: one module edited for several unrelated reasons.
- Speculative Generality: abstraction, parameters, or hooks the spec does not need.
- Message Chains: long a.b().c().d() navigation the caller should not depend on.
- Middle Man: a class or function that mostly delegates onward.
- Refused Bequest: an implementer that ignores or overrides most of what it inherits.`

phase('Scope')

const baseHint = input.base
  ? `The fixed point is \`${input.base}\`.`
  : `No fixed point was given: use the merge-base of \`${head}\` with the default branch (\`git merge-base ${head} origin/HEAD\`, falling back to \`main\` then \`master\`).`

// Tracker ids are strings: a bare number reads as #42, while bd-a1b2.3 or group/project#12 stand as written.
function issueRef(id) {
  const bare = String(id).replace(/^#/, '')
  return /^\d+$/.test(bare) ? `#${bare}` : bare
}
const issueId = input.issue ? String(input.issue).replace(/^#/, '') : ''

const issueHint = input.issue
  ? `The originating issue is \`${issueId}\` and no other: fetch it even if the conversation names a different one.`
  : 'No issue was given: look for issue references in the commit messages (#123, Closes #45) and in the branch name, then for a spec file under docs/, specs/, or .scratch/ matching the branch.'

const specStep = givenSpec
  ? 'The spec was passed in by the caller: do not fetch any issue or spec file. Set spec to `{found: false, source: "", id: "", text: ""}`; the workflow uses the text it was given.'
  : `${issueHint} Fetch it, with its comments, using the read command docs/agents/issue-tracker.md gives for this repo's tracker, and pass the id to it exactly as written: it may be dotted (bd-a1b2.3) or name another project (group/project#12), so never turn it into a number or drop its project. Only if that file is missing, use \`gh api repos/{owner}/{repo}/issues/<n>\` and \`gh api repos/{owner}/{repo}/issues/<n>/comments --paginate\`. Wherever the read goes through \`gh\`, use \`gh api\` (REST): \`gh issue view\` goes through GraphQL, which cloud sessions block. Copy the spec into spec.text with every heading in it, verbatim: its user stories, every AC-N, and any interfaces, under the headings they sit under (a heading can say which repository a criterion belongs to). If an issue was given and fetching it fails, set spec to \`{found: false, source: "", id: "", text: "", problem: "<the error you got>"}\` and carry on with the rest. Set spec.id to the id of the issue you fetched, as the tracker writes it, or "" for a spec file.`

const deltaStep = since
  ? `\n5. This is a re-review: the last round reviewed \`${since}\`. Resolve it with \`git rev-parse\` and check \`git merge-base --is-ancestor <since-sha> <head-sha>\`. If it does not resolve or is not an ancestor (the branch was rebased), set delta to \`{used: false, since: "${since}", changed: [], problem: "<why>"}\`. Otherwise set delta to \`{used: true, since: "<since-sha>", changed}\`, reading changed from \`git diff -U0 <since-sha> <head-sha> -- <the changed files>\` the same way as in step 1.`
  : ''
const riskStep = `\n4. Rate each changed file's structural risk from its part of \`git diff <base-sha>...<head-sha>\`, with every changed file in view: what could the change break beyond the lines shown? Score it 0 to 4. 0: cosmetic (formatting, comments, documentation wording, a rename), no change in behavior. 1: local logic, behavior changes inside existing functions or tests, callers and interfaces untouched. 2: new behavior inside one module (new private functions, branches, or cases other modules do not see). 3: an interface change (a public function's signature, a CLI, a schema, a config or file format, or an instruction contract other code, agents, or users rely on). 4: new structure (a new module or component boundary, shared or global state, a new external dependency, or a new data flow between components). A file is structural at 3 or more. Set risk to \`{ranked: true, structural, files}\`, files riskiest first, each with file, score, and structural, and structural true when any file is. If you cannot read a changed file's diff, set risk to \`{ranked: false, structural: false, files: [], problem: "<why>"}\`.`

const scope = await agent(
  inDir(`Scope a code review of the changes up to \`${head}\`. Do not review anything yet.

${baseHint} The head under review is \`${head}\`.
1. Run the scope script your agent instructions name, with the fixed point and the head, and copy base, head, repo, dirty, diffCommand, shortstat, commits, files, and changed from its JSON as they stand. Only if it fails, record them yourself: resolve the fixed point and the head with \`git rev-parse\`. Set dirty to true when \`git status --porcelain\` lists a changed file with uncommitted edits. Record repo as the owner/name in \`git remote get-url origin\` (no host, no .git), or the name of the directory \`git rev-parse --show-toplevel\` prints when there is no origin. Record diffCommand as \`git diff <base-sha>...<head-sha>\` (three dots, against the merge-base), shortstat as the line \`git diff --shortstat <base-sha>...<head-sha>\` prints, verbatim, the commits from \`git log --oneline <base-sha>..<head-sha>\`, and the changed files from \`git diff --name-only <base-sha>...<head-sha>\`. Record changed from \`git diff -U0 <base-sha>...<head-sha>\`: for each file, every hunk header \`@@ -a,b +c,d @@\` gives the range [c, c+d-1] (d left out means 1), and a pure deletion (d is 0) gives [c, c+1], the lines around the cut.
2. ${specStep}
3. List the standards sources as they stand at the fixed point, never from disk: list them with \`git ls-tree -r --name-only <base-sha>\` and read each with \`git show <base-sha>:<path>\`, so a branch is judged by the rules of the branch it merges into, not by its own edits to them. They are CLAUDE.md and AGENTS.md at the root and in directories the diff touches, CONTEXT.md or CONTEXT-MAP.md, docs/adr/*.md, CODING_STANDARDS.md, CONTRIBUTING.md, and linter or formatter configs (so reviewers know what tooling already enforces). When the fixed point has a REVIEW.md at its root, list it too and set guide from it: source "REVIEW.md", failure, skip, and checks from its Failure, Skip, and Checks sections verbatim (checks "" when it has no Checks section), and minorCap from its Minor cap section as a whole number (if it holds none, use 5 and say why in guide.problem). Without one, set guide to \`{source: "defaults", minorCap: 5, failure: "", skip: ""}\`. Then set skipped to the changed files a skip rule covers: REVIEW.md's, or by default generated files (a generated-file header, *_pb2.py, minified bundles), vendored ones (vendor/, third_party/), and lock files (uv.lock, package-lock.json, *.lock, requirements*.lock). For each check in guide.checks (one bullet each, \`- **<name>**: Trigger: ... Check: ... Source: ...\`), read its Trigger against \`git diff <base-sha>...<head-sha>\` and add \`{name, triggered, why}\` to triggers, with why naming the changed file and hunk that trips it, or what the trigger needs that the diff lacks. Decide triggers only; answering a check is the reviewers' job. When unsure, it is triggered.${riskStep}${deltaStep}

If the fixed point does not resolve or the diff is empty, say so in problem and return every other field empty: base, head, repo, diffCommand, and shortstat as "", commits, files, and standardsSources as [], and spec as \`{found: false, source: "", id: "", text: ""}\`.`),
  { label: 'scope', phase: 'Scope', schema: SCOPE_SCHEMA, effort: 'low', agentType: 'compost:scope' },
)

if (!scope || scope.problem || scope.files.length === 0) {
  const problem = scope ? scope.problem || 'The diff is empty.' : 'The scoping agent did not return.'
  log(problem)
  return { complete: false, problem, notRun: NOT_RUN }
}

const specSource = input.issue ? issueRef(issueId) : givenSpec ? 'the spec passed in' : scope.spec.source
const specDoc = givenSpec ? { found: true, source: specSource, id: issueId, text: givenSpec } : scope.spec

function issueFetchProblem() {
  if (givenSpec || !input.issue) return ''
  if (!scope.spec.found) return scope.spec.problem || 'the scoping agent returned no spec'
  // A local tracker's issue is a markdown file whose only id is its path: scope may report it as the source alone.
  const isFile = /\.md$/i.test(issueId)
  const fetched = issueRef(scope.spec.id || (isFile ? scope.spec.source : ''))
  if (fetched !== specSource) return `the scoping agent fetched ${fetched} instead`
  return ''
}

const fetchProblem = issueFetchProblem()
const specProblem = fetchProblem ? `issue ${specSource} could not be fetched: ${fetchProblem}` : ''
if (specProblem) log(specProblem)

log(`Reviewing ${scope.files.length} files across ${scope.commits.length} commits since ${scope.base.slice(0, 8)}`)

// Line numbers decide pre-existing routing and the delta filter, so reviewers read the committed head whenever disk may differ.
const readAtHead = head === 'HEAD' && !scope.dirty
  ? ''
  : `\nThe working tree may not be at the head under review: read changed files with \`git show ${scope.head}:<path>\`, not from disk.`

const risk = scope.risk && scope.risk.ranked
  ? { ranked: true, structural: scope.risk.structural, files: scope.risk.files }
  : { ranked: false, structural: null, files: [], problem: riskProblem() }

function riskProblem() {
  if (!scope.risk) return 'the scoping agent returned no risk ranking'
  return scope.risk.problem || 'the scoping agent could not rate every file'
}

const fileList = risk.ranked
  ? `Changed files, riskiest first (structural risk 0-4 from scope; read the top ones first):
${risk.files.map(f => `${f.file} (${f.score}${f.structural ? ', structural' : ''})`).join('\n')}`
  : `Changed files:
${scope.files.join('\n')}`

// A delta the scoping agent could not establish is a full review, said so in the result.
const delta = since
  ? scope.delta && scope.delta.used && Array.isArray(scope.delta.changed)
    ? { used: true, since: scope.delta.since, changed: scope.delta.changed }
    : { used: false, since, problem: (scope.delta && scope.delta.problem) || 'the scoping agent returned no delta' }
  : null
if (delta && !delta.used) log(`Reviewing the whole branch: ${delta.problem}`)

const deltaNote = delta && delta.used
  ? `\nThis is a re-review. Judge only the lines changed since the last round, \`git diff ${delta.since} ${scope.head}\`; read the branch diff above for context. The workflow drops a finding at a line outside that diff, so a bug those lines cause elsewhere (a caller they break) is cited at the changed line that causes it, with the broken line in the evidence.`
  : ''

// Without a REVIEW.md, every repo gets the same short guide, which the starter compost:setup offers writes out.
const DEFAULT_MINOR_CAP = 5
const MINOR_ORDER = "List your most important minor first: the workflow keeps Standards' minors first, then Spec's, each in the order listed, up to the cap."

const guide = scope.guide && ['REVIEW.md', 'defaults'].includes(scope.guide.source)
  ? scope.guide
  : { source: 'defaults', minorCap: DEFAULT_MINOR_CAP, problem: 'the scoping agent returned no review guide' }
const minorCap = Number.isInteger(guide.minorCap) && guide.minorCap >= 0 ? guide.minorCap : DEFAULT_MINOR_CAP
const guideProblem = guide.problem || (minorCap === guide.minorCap ? '' : `minor cap ${JSON.stringify(guide.minorCap)} is not a whole number; using ${DEFAULT_MINOR_CAP}`)
const skippedFiles = new Set(Array.isArray(scope.skipped) ? scope.skipped : [])

const guideNote = guide.source === 'REVIEW.md'
  ? `\nReview guide: this repo's REVIEW.md at the base, among the standards sources; read it whole, and it overrides your defaults where it speaks.
- Failure: ${guide.failure || '(not stated; a change that breaks behaviour, loses or leaks data, or blocks a rollback)'}
- Minors: at most ${minorCap} for the whole review. ${MINOR_ORDER}
- Skip: ${guide.skip || '(not stated)'}`
  : `\nReview guide (defaults; the base has no REVIEW.md):
- Failure: a change that breaks behaviour, loses or leaks data, or blocks a rollback.
- Minors: at most ${minorCap} for the whole review. ${MINOR_ORDER}
- Skip: generated, vendored, and lock files, and anything a configured linter or formatter enforces.
- Evidence: every behaviour claim cites a file:line, not an inference from naming.`

// A check is one bullet of the guide's Checks section, `- **<name>**: Trigger: ... Check: ... Source: ...`, its
// continuation lines folded in. The scope agent decides each trigger; a check it gave no decision on runs.
// The indexes of the lines inside a fenced code block. As in CommonMark, a fence opens with three or more backticks
// or tildes indented at most three spaces (a backtick run with another backtick after it is inline code), and closes
// only with a run of the same character at least as long and nothing after it; an unclosed fence runs to the end.
function fencedLineSet(lines) {
  const fenced = new Set()
  for (let i = 0, open = ''; i < lines.length; i++) {
    const [, run = '', rest = ''] = lines[i].match(/^ {0,3}(`{3,}|~{3,})(.*)$/) || []
    if (open) {
      fenced.add(i)
      if (run[0] === open[0] && run.length >= open.length && !rest.trim()) open = ''
    } else if (run && !(run[0] === '`' && rest.includes('`'))) {
      fenced.add(i)
      open = run
    }
  }
  return fenced
}

// One check per top-level bullet; a fenced example or an indented sub-bullet is text of the check above it.
function parseChecks(section) {
  const items = []
  const lines = String(section || '').split('\n')
  const fenced = fencedLineSet(lines)
  lines.forEach((line, i) => {
    const bullet = !fenced.has(i) && line.match(/^[-*+]\s+(.*)$/)
    if (bullet) items.push(bullet[1].trim())
    else if (items.length && line.trim()) items[items.length - 1] += ` ${line.trim()}`
  })
  const named = items.map(text => ({ name: ((text.match(/^\*\*(.+?)\*\*/) || text.match(/^([^:]+):/) || [])[1] || '').trim(), text }))
  return named.filter((check, i) => check.name && named.findIndex(other => sameName(other.name, check.name)) === i)
}
const sameName = (a, b) => String(a || '').trim().toLowerCase() === String(b || '').trim().toLowerCase()

const guideChecks = guide.source === 'REVIEW.md' ? parseChecks(guide.checks) : []
const checks = guideChecks.map(check => {
  const decided = (Array.isArray(scope.triggers) ? scope.triggers : []).find(entry => entry && sameName(entry.name, check.name))
  if (!decided) return { ...check, status: 'triggered', why: 'the scoping agent gave no decision on it, so it runs' }
  return { ...check, status: decided.triggered === false ? 'not triggered' : 'triggered', why: String(decided.why || '') }
})
const triggeredChecks = checks.filter(check => check.status === 'triggered')

const skipNote = skippedFiles.size
  ? `\nSkipped by the review guide; raise nothing in these: ${[...skippedFiles].join(', ')}`
  : ''

const priorNote = prior
  ? `\nEarlier rounds' findings and their rulings:\n${prior}\nDo not raise one of these again unless the lines changed since the last round change it: a fix stands, a pushback stands with its reason, and a pre-existing finding is already recorded.`
  : ''

const diffContext = `Diff: \`${scope.diffCommand}\`${readAtHead}
Commits:
${scope.commits.join('\n')}
${fileList}${guideNote}${skipNote}${deltaNote}${priorNote}`

const repoUnderReview = String(scope.repo || '')
const IN_REPO = `This diff is in ${repoUnderReview || 'a repository the scoping agent could not name'}.`

const SPEC_ONLY = `Grade only against the spec text in this prompt. Do not fetch any issue or spec file yourself (no \`gh issue view\`, no \`gh api\` on issues), even when the diff, the commits, or the conversation name a different one.`

function checksNote() {
  if (!triggeredChecks.length) return ''
  return `

Checks this diff triggers, from the base's REVIEW.md. Answer each check's question against the code. Under checked, give each its own entry whose item starts with the check's name as written here and gives your yes or no, at the file:line that shows it; the workflow fails this axis when a triggered check has no such entry. A check whose answer is a problem is also a finding, citing REVIEW.md and the check.
${triggeredChecks.map(check => `- ${check.text} (triggered: ${check.why})`).join('\n')}`
}

const AXES = [
  {
    name: 'Standards',
    question: "does the code follow this repo's documented standards and domain language?",
    active: true,
    checks: `Standards sources, as they stand at the base ${scope.base} (read each with \`git show ${scope.base}:<path>\`; the branch's own edits to them take effect once it merges, so review those edits as changes, not as rules):
${scope.standardsSources.join('\n') || '(none documented)'}

Check the diff against:
- Every rule in the instructions files and contributing guides above. Cite the file and the rule.
- CONTEXT.md vocabulary: names in the diff that contradict or bypass the glossary's terms.
- ADRs in docs/adr/: changes that go against a recorded decision without a superseding ADR.
- Doc drift: a line in an instructions file, README, or other doc that describes the changed code and no longer matches it after this diff. Cite the doc's file and line.
- The compost canon essays your agent definition points you to, where one applies.
- The smell baseline below.

${SMELL_BASELINE}

Skip anything a linter, formatter, or type checker configured in this repo already enforces.

Under checked, list each rule you read against the diff and each changed file you opened, at the file:line you read.${checksNote()}`,
  },
  {
    name: 'Spec',
    question: 'does the code do what the originating issue asked, no more and no less?',
    active: specDoc.found && !specProblem,
    problem: specProblem,
    schema: SPEC_FINDINGS_SCHEMA,
    checks: `Spec source: ${specSource}
${specDoc.text}

${SPEC_ONLY}

${IN_REPO} A spec can span several repositories, each built and reviewed on its own branch. When the spec itself places an AC-N in another repository (it names that repo on the line defining the AC-N, before its id, or in a heading over that line), this diff cannot meet it: raise no finding for it, and list it under elsewhere with the repo exactly as the spec names it there. The workflow keeps an entry only when that name is on the AC-N's defining line before its id or in a heading over that line. An AC-N the spec does not place in another repository belongs to this one, however unlikely that looks: judge it here. An AC-N with a part in each repo is judged here on this repo's part.

Report:
- Each AC-N that is missing or only partly met. Quote the AC-N; point at the test that should prove it, or say none exists.
- Each interface in the spec whose shape in the code differs from what the spec states.
- Behaviour in the diff nobody asked for (scope creep), at file:line.
- Each AC-N that looks implemented but where the implementation looks wrong.

Under checked, map every acceptance criterion not under elsewhere, across the whole branch even on a re-review: one entry per AC-N, naming it and its verdict (met, partly met, unmet), at the test or code line that shows it. An AC-N with no code or test to point at is a finding (line null) whose claim names it instead.`,
  },
]

function axisPrompt(axis) {
  return `Review this diff on the ${axis.name} axis: ${axis.question}

${diffContext}

${axis.checks}`
}

function lightPrompt(axes) {
  const names = axes.map(axis => axis.name)
  const sections = axes.map(axis => `## ${axis.name} axis: ${axis.question}\n\n${axis.checks}`).join('\n\n')
  return `This diff is small, so you review it alone on ${names.length === 1 ? 'one axis' : 'both axes'}: ${names.join(' and ')}. Keep the axes apart as two reviewers would: set each finding's axis to ${names.map(name => `"${name}"`).join(' or ')}, and under checked list for each axis what you checked on it, each at a file:line, so an axis with no findings reads as looked at, not skipped. Small is no reason to look less hard; it is a reason one reviewer can hold the whole diff.

${diffContext}

${sections}`
}

// The reviewer's severity rubric (agents/reviewer.md, Severity), quoted to the skeptic so it grades by the same lines.
const SEVERITY_RUBRIC = `- blocker: wrong behaviour, a missing or broken AC-N, a semantic invariant broken or failing on the wrong side, data loss, a security hole, a documented rule broken outright, or a test that passes without proving anything.
- major: a real cost the code will pay later: a leaky interface, a domain term used wrongly, a decision that contradicts an ADR, an unhandled failure at a boundary, a doc the diff left wrong.
- minor: a judgement call worth a sentence, such as a baseline smell.`

function skepticPrompt(axis, finding, elsewhereNote) {
  const location = finding.line === null ? finding.file : `${finding.file}:${finding.line}`
  const placed = elsewhereNote
    ? `${IN_REPO} The spec places ${elsewhereNote} in another repository, so this diff cannot meet them: a finding that one of them is missing here is refuted. Every other AC-N belongs to this repo.\n`
    : ''
  const specText = axis.name === 'Spec' ? `\nThe spec the finding was judged against:\n${specDoc.text}\n${SPEC_ONLY}\n${placed}` : ''
  const ruled = prior
    ? `\nEarlier rounds ruled on these findings:\n${prior}\nA finding that repeats one pushed back on there is refuted, unless the code it cites changed since ${delta && delta.used ? delta.since : 'the last round'}.\n`
    : ''
  return `A reviewer made the ${axis.name} finding below about the diff \`${scope.diffCommand}\`. Your job is to refute it.${readAtHead}
${specText}${ruled}
Finding (${finding.severity}) at ${location}:
Claim: ${finding.claim}
Evidence: ${finding.evidence}

Judge the claim as made: what it says the code does, and the harm it says follows (or the rule it says the code breaks). Read the code it cites and what that depends on, and trace the claimed harm from a caller, a documented flow, a test, or an input in the repo to where it goes wrong. Refute it when:
- the code does not behave as claimed;
- the claimed harm does not happen: a guard stops it, it fails loudly where the claim says quietly, or your search finds no caller, flow, or input that reaches it. Show it at the file:line where it stops, not by an argument that a model or parser will not misread untrusted text crossing a quoting or escaping boundary. Refute only when none of the paths the claim names, the headline one or not, reaches the harm, even if a different, smaller defect you found remains, which you name in the reason instead;
- it names only a rule and that rule (as the base has it) or AC-N does not exist, or the code does not break it outright (a baseline smell or a habit of the codebase is not a documented rule);
- something elsewhere (a test, a caller, a later hunk) already answers it;
- it is a nit a configured linter owns, an ask for something nobody uses, or an ask for new handling of a state (a null, an error, a race) that neither the evidence nor your own search finds a caller or input to produce.
An input that a person or another program produces (a hook or tool payload, a transcript, a file a user writes, a network response, a command someone runs) is not in the repo, so finding no example of it there shows nothing: refute on its absence only with the file:line of a check that rejects it, or the producer's documented format that rules it out. Set harm to what you found; an uphold with harm none is a refute.

When the claimed harm happens, uphold it, even with a missing or misquoted rule (give the correction) or a spec that does not mention it (set outsideSpec). Then grade its severity by this rubric, as if you had found the defect yourself, never above the reviewer's:
${SEVERITY_RUBRIC}${guide.failure ? `\nThe review guide's Failure section says what a blocker is in this repo: ${guide.failure}` : ''}
Grade the kind of harm that happens, not its likelihood: data loss on a rare path is still data loss, and a short window or an unlikely input is no reason to grade lower. The claimed harm in a smaller form (one row lost, not all) is a lower grade, not a refute. To lower it more than one step, give in limit the file:line of the guard, caller, or flow that caps the harm; without one it drops one step. Say whether this diff introduced the defect: it did not only when the claimed harm happens the same way at the base (git show <base>:<path>); a diff that adds the path, caller, or input reaching an older line, or adds a check that misses it, introduced it, whatever line it sits on. When you can't tell whether the claimed harm happens, say unsure.`
}

async function judge(axis, finding, index, elsewhereNote) {
  const votes = await parallel(
    Array.from({ length: skepticsPerFinding }, (_, vote) => () =>
      agent(inDir(skepticPrompt(axis, finding, elsewhereNote)), {
        label: `${axis.name} skeptic ${index + 1}.${vote + 1}`,
        phase: axis.name,
        schema: VERDICT_SCHEMA,
        agentType: 'compost:skeptic',
      }),
    ),
  )
  const cast = votes.filter(Boolean)
  const failed = votes.length - cast.length
  const reasons = cast.map(v => v.reason)
  if (cast.length === 0) return { finding, verdict: 'unjudged', failed, reasons }
  // An uphold that found neither the claimed harm nor a broken rule has nothing left to fix: it counts as a refute.
  const upholders = cast.filter(v => v.verdict === 'unsure' || (v.verdict === 'uphold' && v.harm !== 'none'))
  if (upholders.length * 2 <= cast.length) return { finding, verdict: 'refuted', failed, reasons }
  const most = test => upholders.filter(test).length * 2 > upholders.length
  // As with a reviewer's pre-existing grade, the claim is believed only where the diff provably left the line alone.
  if (most(v => v.introduced === false) && placedOutsideDiff(finding)) return { finding, verdict: 'preExisting', failed, reasons }
  return { finding: settleFinding(axis, finding, upholders, most), verdict: 'survived', failed, reasons }
}

const SEVERITIES = ['blocker', 'major', 'minor']
const CITES_LINE = /[\w./-]+\.\w+:\d+/

// A skeptic can lower a finding's severity or correct its citation, never raise it: the most severe deserved
// severity among the upholding votes wins, capped at the reviewer's. A vote lowers it more than one step only when it
// cites the file:line that caps the harm. When most upholders can't tell, it drops to minor.
function settleFinding(axis, finding, upholders, most) {
  const reviewerRank = Math.max(0, SEVERITIES.indexOf(finding.severity))
  const deserved = vote => {
    const rank = SEVERITIES.indexOf(vote.severity)
    return rank > reviewerRank + 1 && !CITES_LINE.test(vote.limit || '') ? reviewerRank + 1 : rank
  }
  // Only a vote that upholds the defect says what it deserves; an unsure vote only counts toward the drop to minor.
  const ranks = upholders.filter(v => v.verdict === 'uphold').map(deserved).filter(rank => rank >= 0)
  let rank = Math.max(reviewerRank, ranks.length ? Math.min(...ranks) : reviewerRank)
  const unsure = most(v => v.verdict === 'unsure')
  if (unsure) rank = SEVERITIES.length - 1
  const severity = SEVERITIES[rank]
  const correction = upholders.map(v => v.correction).find(Boolean)
  return {
    ...finding,
    severity,
    ...(severity !== finding.severity ? { reviewerSeverity: finding.severity } : {}),
    ...(unsure ? { unsure: true } : {}),
    ...(correction ? { correction } : {}),
    ...(axis.name === 'Spec' && most(v => v.outsideSpec === true) ? { outsideSpec: true } : {}),
  }
}

// Reviewers cite paths from the repo root; a './' prefix or an absolute path is mapped back to the changed file it ends with.
function repoPath(file) {
  const path = String(file || '').replace(/^\.\//, '')
  if (!path.startsWith('/')) return path
  return scope.files.find(changedFile => path.endsWith(`/${changedFile}`)) || path
}

// A finding's line is changed when a hunk of the diff covers it; a null line is about something absent, never a changed line.
function isChanged(changed, file, line) {
  if (line === null || line === undefined) return false
  const entry = (Array.isArray(changed) ? changed : []).find(e => e && e.file === file)
  return Boolean(entry) && (entry.lines || []).some(([start, end]) => line >= start && line <= end)
}

// A pre-existing finding is believed only where the diff provably left the line alone; at a changed line, or one
// nobody can place, it is the diff's and is judged as a major.
function placedOutsideDiff(finding) {
  return Array.isArray(scope.changed) && typeof finding.line === 'number' && !isChanged(scope.changed, finding.file, finding.line)
}

function routePreExisting(findings) {
  const routed = { kept: [], preExisting: [] }
  for (const finding of findings) {
    if (finding.severity !== 'pre-existing') routed.kept.push(finding)
    else if (placedOutsideDiff(finding)) routed.preExisting.push(finding)
    else routed.kept.push({ ...finding, severity: 'major' })
  }
  return routed
}

const listingKey = finding => `${finding.file}:${finding.line}:${finding.claim}`

function worthSkeptic(finding) {
  return finding.severity !== 'minor'
}

function unjudgedAfterThrow(finding) {
  return { finding, verdict: 'unjudged', failed: skepticsPerFinding, reasons: ['the skeptic stage threw'] }
}

function failedAxis(name, status) {
  return { axis: name, status: `failed: ${status}`, complete: false, survivors: [], refuted: [], unjudged: [], preExisting: [] }
}

function changedLines(shortstat) {
  const count = kind => Number((String(shortstat || '').match(new RegExp(`(\\d+) ${kind}`)) || [0, 0])[1])
  return /\d+ files? changed/.test(shortstat || '') ? count('insertion') + count('deletion') : null
}

// A light review has to prove the diff small and not structural; an unreadable line count, or structural risk
// nobody ranked, runs it in full.
const lineCount = changedLines(scope.shortstat)
const light = !forceFull
  && lineCount !== null
  && lineCount <= LIGHT_MAX_CHANGED_LINES
  && risk.structural === false

const FILE_LINE = /[\w./-]+(:|#L)\d+/
const specReading = readSpec(specDoc.text)

// A spec's acceptance criteria, and the repository it places each in, read from its markdown.
function readSpec(text) {
  const lines = String(text || '').split('\n')
  const criteria = [...new Set(String(text || '').match(/\bAC-\d+\b/g) || [])]
  const named = new Map(criteria.map(id => [id, new RegExp(`\\b${id}\\b`)]))
  const names = (id, mention) => named.get(id).test(String(mention))
  // Lines inside a fenced code block, so a shell comment there ("# install the CLI") is never read as a heading. A
  // heading, like a fence, is indented at most three spaces.
  const fenced = fencedLineSet(lines)
  const headingLevel = (line, i) => (fenced.has(i) ? 0 : ((line.match(/^ {0,3}(#{1,6})\s/) || [])[1] || '').length)

  // The line that defines an AC-N: one it leads, after markup only ("#### AC-3", "- **AC-3** Given"), or one where its id
  // is followed by a colon ("- web-ui: AC-3:"), so a story or another criterion that mentions it first does not decide
  // where it lives. Without one, its first mention. Lines in a code fence (sample output) count only when nothing else does.
  function definitionOf(id) {
    const leads = new RegExp(`^(\\s|#|[-*+]|\\[[ xX]\\]|\\d+\\.)*${named.get(id).source}`)
    const colon = new RegExp(`${named.get(id).source}\\**\\s*:`)
    const prose = (line, i) => !fenced.has(i)
    const at = lines.findIndex((line, i) => prose(line, i) && (leads.test(line) || colon.test(line)))
    if (at >= 0) return at
    const mention = lines.findIndex((line, i) => prose(line, i) && names(id, line))
    return mention >= 0 ? mention : lines.findIndex(line => names(id, line))
  }

  // The spec text that can place an AC-N in a repo: its defining line before its id, and the headings over that line.
  function placementOf(id) {
    const at = definitionOf(id)
    const placing = [lines[at].slice(0, lines[at].search(named.get(id)))]
    let level = headingLevel(lines[at], at) || 7
    for (let i = at - 1; i >= 0; i--) {
      const own = headingLevel(lines[i], i)
      if (own && own < level) {
        placing.push(lines[i])
        level = own
      }
    }
    return placing
  }

  const escapeRegExp = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const namesRepo = (text, repo) => new RegExp(`(^|[^\\w./-])${escapeRegExp(repo)}($|[^\\w./-])`, 'i').test(text)
  // A fork can share its upstream's name, and its origin is the fork: compare names alone, and on a tie judge the AC-N here.
  const repoName = repo => repo.toLowerCase().split('/').pop()

  function refusal(id, repo, repoUnderReview) {
    if (!repoUnderReview) return 'the repo under review is unknown'
    if (!repo) return 'it names no repo'
    if (repoName(repo) === repoName(repoUnderReview)) return `${repo} is the repo under review`
    if (!placementOf(id).some(text => namesRepo(text, repo))) {
      return `the spec does not place it in ${repo} (on its defining line before its id, or in a heading over that line)`
    }
    return ''
  }

  // The accepted AC-N grouped by repo, in the order the reviewer listed them, under each repo's first spelling.
  function noteOf(accepted) {
    const groups = new Map()
    for (const { ac, repo } of accepted) {
      const key = repo.toLowerCase()
      if (!groups.has(key)) groups.set(key, { repo, acs: [] })
      groups.get(key).acs.push(ac)
    }
    return [...groups.values()].map(group => `${group.acs.join(', ')} (${group.repo})`).join('; ')
  }

  // Splits the reviewer's elsewhere list into the entries the spec backs and the first reason each other AC-N was refused.
  function placeElsewhere(entries, repoUnderReview) {
    const accepted = []
    const refused = {}
    for (const entry of Array.isArray(entries) ? entries : []) {
      const id = criteria.find(known => entry && known.toLowerCase() === String(entry.ac || '').trim().toLowerCase())
      if (!id || accepted.some(kept => kept.ac === id)) continue
      const repo = String(entry.repo || '').trim()
      const why = refusal(id, repo, repoUnderReview)
      if (!why) accepted.push({ ac: id, repo })
      else if (!refused[id]) refused[id] = why
    }
    return { accepted, refused, note: noteOf(accepted) }
  }

  return {
    criteria,
    namedIn: mention => criteria.filter(id => names(id, mention)),
    placeElsewhere,
    unmapped: (mentions, placement) => criteria
      .filter(id => !mentions.some(mention => names(id, mention)) && !placement.accepted.some(entry => entry.ac === id)),
  }
}

// Returns why the reviewer's record of what it checked falls short, or '' when it holds.
function uncheckedReason(axis, review, placed, kept) {
  const entries = Array.isArray(review.checked) ? review.checked : []
  if (entries.length === 0) {
    return review.findings.length ? 'the reviewer did not say what it checked' : 'the reviewer returned no findings and no record of what it checked'
  }
  const cited = entries.filter(entry => entry && FILE_LINE.test(String(entry.at || '')))
  if (cited.length === 0) return 'the reviewer cited no file:line for anything it checked'
  if (axis.name === 'Standards') {
    // As with an AC-N on Spec, a triggered check counts as answered only by a cited entry that names it.
    const unanswered = triggeredChecks
      .filter(check => !cited.some(entry => String(entry.item || '').toLowerCase().includes(check.name.toLowerCase())))
      .map(check => check.name)
    return unanswered.length ? `the reviewer did not answer check${unanswered.length > 1 ? 's' : ''} ${unanswered.join(', ')} at a file:line` : ''
  }
  if (axis.name !== 'Spec') return ''
  // A finding about an AC-N (one with no line to cite, or one only partly met) maps it too. Its claim must
  // name the AC-N: evidence quotes AC-Ns in passing, which says nothing about whether they were checked.
  const unmapped = specReading.unmapped([...cited.map(entry => entry.item), ...kept.map(f => f.claim)], placed)
  const refusals = unmapped.filter(id => placed.refused[id]).map(id => `refused ${id} elsewhere: ${placed.refused[id]}`)
  if (!unmapped.length) return ''
  return `the reviewer did not map ${unmapped.join(', ')} to the code${refusals.length ? ` (${refusals.join('; ')})` : ''}`
}

async function settleAxis(review, axis) {
  if (review && review.skipped && axis.problem) return failedAxis(axis.name, axis.problem)
  if (review && review.skipped) {
    return { axis: axis.name, status: 'skipped: no spec found', complete: true, survivors: [], refuted: [], unjudged: [], preExisting: [] }
  }
  if (!review) return failedAxis(axis.name, 'the reviewer did not return')
  // A failed record fails the axis but keeps its findings: losing a real blocker is worse than a skimpy review.
  const placed = axis.name === 'Spec' ? specReading.placeElsewhere(review.elsewhere, repoUnderReview) : null
  review = { ...review, findings: review.findings.map(finding => ({ ...finding, file: repoPath(finding.file) })) }
  const notVerifiableHere = placed && placed.note ? `; not verifiable here: ${placed.note}` : ''
  const skippedOut = review.findings.filter(finding => skippedFiles.has(finding.file))
  const skipOutNote = skippedOut.length ? `, ${skippedOut.length} in skipped files dropped` : ''
  const routed = routePreExisting(review.findings.filter(finding => !skippedOut.includes(finding)))
  const { preExisting } = routed
  // On a re-review, a finding at a line nobody touched since the last round was that round's to raise; a Spec
  // finding that names an AC-N stays, since Spec maps every AC-N across the whole branch every round.
  const namesAc = finding => axis.name === 'Spec' && specReading.namedIn(finding.claim).length > 0
  const outsideDelta = delta && delta.used
    ? routed.kept.filter(finding => typeof finding.line === 'number' && !namesAc(finding) && !isChanged(delta.changed, finding.file, finding.line))
    : []
  const kept = routed.kept.filter(finding => !outsideDelta.includes(finding))
  // Only a finding the workflow keeps maps an AC-N: one it dropped or set apart says nothing the caller will see.
  const unchecked = uncheckedReason(axis, review, placed, kept)
  const outsideNote = outsideDelta.length ? `, ${outsideDelta.length} outside the delta dropped` : ''
  const serious = kept.filter(worthSkeptic)
  const unverified = kept
    .filter(finding => !worthSkeptic(finding))
    .map(finding => ({ ...finding, unverified: true }))
  const judged = (await pipeline(serious, (finding, _item, index) => judge(axis, finding, index, placed ? placed.note : '')))
    .map((j, i) => j || unjudgedAfterThrow(serious[i]))
  const withVerdict = verdict => judged.filter(j => j.verdict === verdict)
  const unjudged = withVerdict('unjudged')
  if (unjudged.length > 0) log(`${axis.name}: ${unjudged.length} findings have no skeptic verdict`)
  // Counted after the skeptics, so a bug one routes to preExisting shows in the status beside the reviewer's own.
  const bySkeptic = withVerdict('preExisting')
  const allPreExisting = preExisting.length + bySkeptic.length
  const preExistingNote = allPreExisting ? `, ${allPreExisting} pre-existing${bySkeptic.length ? ` (${bySkeptic.length} by skeptic)` : ''}` : ''
  return {
    axis: axis.name,
    status: unchecked
      ? `failed: ${unchecked}${skipOutNote}${preExistingNote}${outsideNote}${notVerifiableHere}`
      : `${light ? 'reviewed (light)' : 'reviewed'}: ${review.findings.length} findings raised, ${unverified.length} left unverified${skipOutNote}${preExistingNote}${outsideNote}${notVerifiableHere}`,
    complete: !unchecked,
    checked: review.checked,
    ...(placed ? { elsewhere: placed.accepted } : {}),
    survivors: [
      ...withVerdict('survived').map(j => ({ ...j.finding, upheldBecause: j.reasons, failedVotes: j.failed })),
      ...unverified,
    ],
    refuted: withVerdict('refuted').map(j => ({ ...j.finding, refutedBecause: j.reasons, failedVotes: j.failed })),
    unjudged: unjudged.map(j => ({ ...j.finding, reasons: j.reasons, failedVotes: j.failed })),
    preExisting: [...preExisting, ...bySkeptic.map(j => ({ ...j.finding, preExistingBecause: j.reasons }))],
    listed: kept.map(listingKey),
  }
}

function reviewOne(axis) {
  if (!axis.active) return { skipped: true, findings: [] }
  return agent(inDir(axisPrompt(axis)), {
    label: `${axis.name} reviewer`,
    phase: axis.name,
    schema: axis.schema || FINDINGS_SCHEMA,
    agentType: 'compost:reviewer',
  })
}

async function reviewLight() {
  const active = AXES.filter(axis => axis.active)
  const review = await agent(inDir(lightPrompt(active)), {
    label: 'Light reviewer',
    phase: 'Standards',
    schema: lightFindingsSchema(active.map(axis => axis.name)),
    agentType: 'compost:reviewer',
  }).catch(() => null)
  // The schema allows only active axes; a finding that slips through untagged stays under Standards, never dropped.
  const axisOf = finding => (active.some(axis => axis.name === finding.axis) ? finding.axis : 'Standards')
  const share = axis => review && {
    findings: review.findings.filter(finding => axisOf(finding) === axis.name),
    checked: (review.checked || {})[axis.name],
    elsewhere: review.elsewhere,
  }
  return pipeline(AXES, axis => (axis.active ? share(axis) : { skipped: true, findings: [] }), settleAxis)
}

const results = light ? await reviewLight() : await pipeline(AXES, reviewOne, settleAxis)

const [standards, spec] = results.map((result, i) => result || failedAxis(AXES[i].name, 'the review stage threw'))

// A real defect the spec doesn't ask for is a Standards finding, not a Spec one: it moves over and keeps its verdict.
// One that Standards already holds at the same file:line is the same defect twice, so only the Standards copy stays.
const outsideSpec = spec.survivors.filter(finding => finding.outsideSpec)
if (outsideSpec.length) {
  const atLine = finding => `${finding.file}:${finding.line}`
  const held = new Set(standards.survivors.map(atLine))
  const moved = outsideSpec.filter(finding => !held.has(atLine(finding)))
  spec.survivors = spec.survivors.filter(finding => !finding.outsideSpec)
  standards.survivors = [...standards.survivors, ...moved.map(finding => ({ ...finding, movedFrom: 'Spec' }))]
  standards.listed = [...(standards.listed || []), ...moved.map(listingKey)]
  const folded = outsideSpec.length - moved.length
  spec.status += `, ${outsideSpec.length} outside the spec moved to Standards${folded ? ` (${folded} already there)` : ''}`
}

// The guide's minor cap holds for the whole review: Standards' minors first, each axis in the order its reviewer
// listed them. A finding a skeptic lowered to
// minor is exempt: the reviewer graded it higher, and the cap is for the reviewer's own small findings.
let minorBudget = minorCap
let minorsCut = 0
for (const axisResult of [standards, spec]) {
  const listed = axisResult.listed || []
  const minors = axisResult.survivors
    .filter(finding => finding.severity === 'minor' && !finding.reviewerSeverity)
    .sort((a, b) => listed.indexOf(listingKey(a)) - listed.indexOf(listingKey(b)))
  const cut = minors.slice(minorBudget)
  minorBudget = Math.max(0, minorBudget - minors.length)
  minorsCut += cut.length
  axisResult.survivors = axisResult.survivors.filter(finding => !cut.includes(finding))
  if (cut.length) axisResult.status += `, ${cut.length} minors cut by the cap`
  delete axisResult.listed
}

function worst(axisResult) {
  const order = ['blocker', 'major', 'minor']
  const sorted = [...axisResult.survivors].sort((a, b) => order.indexOf(a.severity) - order.indexOf(b.severity))
  return sorted.length ? `${sorted[0].severity}: ${sorted[0].claim}` : 'none'
}

const complete = standards.complete && spec.complete

return {
  base: scope.base,
  head: scope.head,
  specSource,
  risk,
  path: light ? 'light' : 'full',
  ...(delta ? { delta: delta.used ? { used: true, since: delta.since } : delta } : {}),
  complete,
  ...(complete ? {} : { problem: [standards, spec].filter(a => !a.complete).map(a => `${a.axis} ${a.status}`).join('; ') }),
  standards,
  spec,
  guide: { source: guide.source, minorCap, ...(guideProblem ? { problem: guideProblem } : {}) },
  ...(checks.length ? { checks: checks.map(({ name, status, why }) => ({ name, status, why })) } : {}),
  notRun: NOT_RUN,
  summary: [
    ...[standards, spec]
      .map(a => `${a.axis}: ${a.status}, ${a.survivors.length} survived, ${a.refuted.length} refuted, ${a.unjudged.length} unjudged; worst ${worst(a)}`),
    `Review guide: ${guide.source}; minor cap ${minorCap}, ${minorsCut} cut${guideProblem ? ` (${guideProblem})` : ''}`,
    ...(checks.length ? [`Checks: ${checks.map(check => `${check.name} ${check.status}`).join('; ')}`] : []),
    `Not run here: ${NOT_RUN.join('; ')}`,
  ].join('\n'),
}
