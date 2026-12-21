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
      description: "The scope script's guide, as it printed it: the review guide in force at the base",
      required: ['source', 'minorCap', 'failure', 'skip', 'evidence', 'checks'],
      properties: {
        source: { type: 'string', enum: ['REVIEW.md', 'defaults'] },
        minorCap: { type: 'integer', minimum: 0 },
        failure: { type: 'string' },
        skip: { type: 'string' },
        evidence: { type: 'string' },
        checks: { type: 'string' },
        problem: { type: 'string' },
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
      description: "Only when a since commit was given: the scope script's delta, as it printed it",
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
      description: 'Your structural risk rating of each changed file',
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
  description: 'What you checked, each entry at the file:line you read',
  items: {
    type: 'object',
    required: ['item', 'at'],
    properties: {
      item: { type: 'string', description: 'What you checked, with your verdict on it' },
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
            description: 'pre-existing: at a line this diff did not change',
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
    verdict: { enum: ['uphold', 'refute', 'unsure'] },
    harm: { enum: ['reached', 'rule', 'none'] },
    introduced: { type: 'boolean', description: 'Whether this diff introduced the defect' },
    severity: { enum: ['blocker', 'major', 'minor'], description: 'The severity the harm earns' },
    limit: { type: 'string', description: 'The file:line of the guard, caller, or flow that caps the harm' },
    correction: { type: 'string', description: 'The citation the finding should have made, or that none applies' },
    outsideSpec: { type: 'boolean', description: 'Spec findings: the defect is real but the spec does not ask for it' },
    reason: { type: 'string', description: 'What you checked, with file:line, and what it showed' },
  },
}

// A task sheet: one `Label: value` fact a line, every label named in the agent's definition, which holds every rule.
// An empty value is left out, so an optional fact is there or not. A list, and a multi-line value, sit indented below
// the label, a list item's own further lines deeper than the next item's start.
function task(lines) {
  const present = value => value !== null && value !== undefined && value !== '' && !(Array.isArray(value) && value.length === 0)
  const indented = (text, first, rest) => text.split('\n').map((line, i) => (line ? `${i ? rest : first}${line}` : '')).join('\n')
  return lines
    .filter(([, value]) => present(value))
    .map(([label, value]) => {
      if (Array.isArray(value)) return `${label}:\n${value.map(item => indented(String(item), '  ', '    ')).join('\n')}`
      const text = String(value)
      return text.includes('\n') ? `${label}:\n${indented(text, '  ', '  ')}` : `${label}: ${text}`
    })
    .join('\n')
}

phase('Scope')

// Tracker ids are strings: a bare number reads as #42, while bd-a1b2.3 or group/project#12 stand as written.
function issueRef(id) {
  const bare = String(id).replace(/^#/, '')
  return /^\d+$/.test(bare) ? `#${bare}` : bare
}
const issueId = input.issue ? String(input.issue).replace(/^#/, '') : ''

const scope = await agent(
  task([
    ['Checkout', dir],
    ['Fixed point', input.base || 'none given'],
    ['Head', head],
    ['Issue', givenSpec ? '' : issueId || 'none given'],
    ['Spec', givenSpec ? 'passed in by the caller' : ''],
    ['Last round reviewed', since],
  ]),
  { label: 'scope', phase: 'Scope', schema: SCOPE_SCHEMA, effort: 'low', agentType: 'compost:scope' },
)

function scopeProblem() {
  if (!scope) return 'The scoping agent did not return.'
  if (scope.problem) return scope.problem
  if (scope.files.length === 0) return 'The diff is empty.'
  if (!scope.guide) return 'The scoping agent returned no review guide.'
  return ''
}

const problem = scopeProblem()
if (problem) {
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
const readAt = head === 'HEAD' && !scope.dirty ? '' : scope.head

const risk = scope.risk && scope.risk.ranked
  ? { ranked: true, structural: scope.risk.structural, files: scope.risk.files }
  : { ranked: false, structural: null, files: [], problem: riskProblem() }

function riskProblem() {
  if (!scope.risk) return 'the scoping agent returned no risk ranking'
  return scope.risk.problem || 'the scoping agent could not rate every file'
}


// A delta the scoping agent could not establish is a full review, said so in the result.
const delta = since
  ? scope.delta && scope.delta.used && Array.isArray(scope.delta.changed)
    ? { used: true, since: scope.delta.since, changed: scope.delta.changed }
    : { used: false, since, problem: (scope.delta && scope.delta.problem) || 'the scoping agent returned no delta' }
  : null
if (delta && !delta.used) log(`Reviewing the whole branch: ${delta.problem}`)


const guide = scope.guide
const minorCap = guide.minorCap
const guideProblem = guide.problem || ''
const skippedFiles = new Set(Array.isArray(scope.skipped) ? scope.skipped : [])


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

const repoUnderReview = String(scope.repo || '')

const AXES = [
  {
    name: 'Standards',
    active: true,
  },
  {
    name: 'Spec',
    active: specDoc.found && !specProblem,
    problem: specProblem,
    schema: SPEC_FINDINGS_SCHEMA,
  },
]

function reviewerTask(axes, light) {
  const names = axes.map(axis => axis.name)
  const onStandards = names.includes('Standards')
  const onSpec = names.includes('Spec')
  return task([
    ['Checkout', dir],
    ['Axes', names.join(', ')],
    ['Light review', light ? 'yes' : ''],
    ['Repo', repoUnderReview || 'unknown'],
    ['Diff', scope.diffCommand],
    ['Read files at', readAt],
    ['Commits', scope.commits],
    risk.ranked
      ? ['Changed files, riskiest first', risk.files.map(f => `${f.file} (${f.score}${f.structural ? ', structural' : ''})`)]
      : ['Changed files', scope.files],
    ['Review guide', guide.source],
    ['Failure', guide.failure],
    ['Minor cap', minorCap],
    ['Skip', guide.skip],
    ['Evidence', guide.evidence],
    ['Skipped files', [...skippedFiles]],
    ['Standards sources at base', onStandards ? scope.standardsSources : []],
    ['Triggered checks', onStandards ? triggeredChecks.map(check => `- ${check.text} (triggered: ${check.why})`) : []],
    ['Spec source', onSpec ? specSource : ''],
    ['Spec', onSpec ? specDoc.text : ''],
    ['Changed since last round', delta && delta.used ? `git diff ${delta.since} ${scope.head}` : ''],
    ['Earlier rulings', prior],
  ])
}

function skepticTask(axis, finding, elsewhereNote) {
  return task([
    ['Checkout', dir],
    ['Axis', axis.name],
    ['Repo', repoUnderReview || 'unknown'],
    ['Diff', scope.diffCommand],
    ['Read files at', readAt],
    ['Finding', `${finding.severity} at ${finding.line === null ? finding.file : `${finding.file}:${finding.line}`}`],
    ['Claim', finding.claim],
    ['Evidence', finding.evidence],
    ['Failure', guide.failure],
    ['Spec', axis.name === 'Spec' ? specDoc.text : ''],
    ['Elsewhere', elsewhereNote || ''],
    ['Earlier rulings', prior],
    ['Changed since', delta && delta.used ? delta.since : ''],
  ])
}

async function judge(axis, finding, index, elsewhereNote) {
  const votes = await parallel(
    Array.from({ length: skepticsPerFinding }, (_, vote) => () =>
      agent(skepticTask(axis, finding, elsewhereNote), {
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
  return agent(reviewerTask([axis], false), {
    label: `${axis.name} reviewer`,
    phase: axis.name,
    schema: axis.schema || FINDINGS_SCHEMA,
    agentType: 'compost:reviewer',
  })
}

async function reviewLight() {
  const active = AXES.filter(axis => axis.active)
  const review = await agent(reviewerTask(active, true), {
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
