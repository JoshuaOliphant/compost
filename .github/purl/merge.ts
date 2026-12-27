// What the watched repo runs once its checks start on the agent's pull request: it merges the one
// commit that the owner's passkey signed, or closes the pull request and says why. It runs from main's
// own copy, with GitHub's token, and never runs or checks out anything from the pull request. The agent
// can't merge, and this trusts nothing it says: whatever counts is signed, or read from GitHub.

import { readFile } from "node:fs/promises";
import { setTimeout as sleep } from "node:timers/promises";
import { commands } from "./commands.ts";
import { mergeChallenge, type Owner, tapIn, wrongWith } from "./tap.ts";

export interface Rules extends Owner {
  /** The checks that have to pass, by the names GitHub shows. */
  checks: string[];
  /** Files whose words may change, as patterns. Nothing outside these and `lines` may. */
  words: string[];
  /** The only files that may be new. */
  fresh?: string[];
  /** Files in which only lines of one shape may change. */
  lines: Record<string, string>;
}

interface Pull {
  number: number;
  state: string;
  merged_at: string | null;
  body: string | null;
  head: { ref: string; sha: string; repo: { full_name: string } | null };
  base: { ref: string };
}

interface Entry {
  path: string;
  mode: string;
  type: string;
  sha: string;
}

export interface Means {
  api: string;
  repo: string;
  token: string;
  rules: Rules;
  /** The commit of main that the rules, and this code, were read from. */
  rulesAt: string;
  now: () => number;
  /** How long to wait between two looks at the checks, in milliseconds. */
  pause: number;
}

const MINUTE = 60_000;
const TAP_LASTS = 30 * MINUTE;
const CHECKS_TAKE = 20 * MINUTE;
/** The one call that moves a branch only from the commit it's thought to be at. */
const MOVE =
  "mutation ($input: UpdateRefsInput!) { updateRefs(input: $input) { clientMutationId } }";

/** A reason to say no, in words that hold nothing a stranger wrote. */
class No extends Error {}

/** Whether the only lines that differ have the one shape, both as they were and as they are. */
function onlyChanges(shape: string, before: string, after: string): boolean {
  const [was, is] = [before.split("\n"), after.split("\n")];
  const line = new RegExp(`^(?:${shape})$`);
  return (
    was.length === is.length &&
    was.every((l, i) => l === is[i] || (line.test(l) && line.test(is[i] as string)))
  );
}

/** The part of a skill that can switch on tools and hooks. One that never ends is all of the text. */
const frontmatter = (text: string) =>
  /^\s*---/.test(text)
    ? (/^\uFEFF?---[^\n]*\n.*?\n---[^\n]*(?:\n|$)/s.exec(text)?.[0] ?? text)
    : "";

export async function merge(number: number, means: Means): Promise<string> {
  const { api, repo, token, rules, rulesAt, now, pause } = means;
  const ask = (method: string, url: string, body?: object) =>
    fetch(url, {
      method,
      headers: {
        accept: "application/vnd.github+json",
        authorization: `Bearer ${token}`,
        "content-type": "application/json",
      },
      ...(body && { body: JSON.stringify(body) }),
      redirect: "error",
      signal: AbortSignal.timeout(MINUTE),
    });
  const call = async <T>(method: string, path: string, body?: object): Promise<T> => {
    const url = `${api}/repos/${repo}${path}`;
    let response = await ask(method, url, body);
    // Reading again is safe, and a merge that waited minutes for checks shouldn't fall to one hiccup.
    for (let tries = 1; method === "GET" && response.status >= 500 && tries < 4; tries++) {
      await sleep(pause);
      response = await ask(method, url, body);
    }
    if (!response.ok) throw new Error(`GitHub answered ${response.status} to ${method} ${path}`);
    return (response.status === 204 ? undefined : await response.json()) as T;
  };
  const pull = () => call<Pull>("GET", `/pulls/${number}`);
  const mainNow = async (branch: string) =>
    (await call<{ object: { sha: string } }>("GET", `/git/ref/heads/${branch}`)).object.sha;
  const tree = async (commit: string) => {
    const { tree: entries, truncated } = await call<{ tree: Entry[]; truncated: boolean }>(
      "GET",
      `/git/trees/${commit}?recursive=1`,
    );
    if (truncated) throw new No("the repo is too large to compare");
    return new Map(entries.filter((e) => e.type !== "tree").map((e) => [e.path, e]));
  };
  const textOf = async (entry: Entry | undefined) => {
    if (!entry) return "";
    const { content } = await call<{ content: string }>("GET", `/git/blobs/${entry.sha}`);
    try {
      return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
        Buffer.from(content, "base64"),
      );
    } catch {
      throw new No("it holds a file that isn't text");
    }
  };

  /** Everything about the pull request that has to hold when it's opened, and still at the end. */
  const signed = async (lasts: number): Promise<{ head: string; base: string }> => {
    const { state, body, head, base } = await pull();
    if (state !== "open") throw new No("it's already closed");
    if (head.repo?.full_name !== repo) throw new No("it comes from another repo");
    if (base.ref !== "main") throw new No("it isn't for main");
    const tap = tapIn(body ?? "");
    if (!tap) throw new No("it doesn't hold one signed tap");
    if (tap.repo !== repo) throw new No("its tap is for another repo");
    const why = wrongWith(tap, mergeChallenge(tap), rules);
    if (why) throw new No(`its tap doesn't count: ${why}`);
    const age = now() - Date.parse(tap.at);
    if (!(age > -2 * MINUTE && age < lasts)) throw new No("its tap is too old");
    if (tap.head !== head.sha) throw new No("its tap is for another commit");
    // One commit has one branch name, so a second pull request for it is the same tap again.
    const own = `purl/${tap.head.slice(0, 12)}`;
    if (head.ref !== own) throw new No("its branch isn't named for its commit");
    const from = encodeURIComponent(`${repo.split("/")[0]}:${own}`);
    const all = await call<Pull[]>("GET", `/pulls?state=all&head=${from}`);
    if (all.some((other) => other.number !== number)) throw new No("its tap was used before");
    // Closing it takes the tap back, and opening it again starts the checks and this once more.
    const past = await call<{ event: string }[]>("GET", `/issues/${number}/events?per_page=100`);
    if (past.length >= 100) throw new No("too much has happened to it to read all of it");
    if (past.some(({ event }) => event === "closed")) throw new No("it was closed before");
    if ((await mainNow(base.ref)) !== tap.base) throw new No("main has moved since the tap");
    // Main can move between reading the rules and here, and take back a key or a path on the way.
    if (tap.base !== rulesAt) throw new No("the rules were read from another main than the tap's");
    return tap;
  };

  const inBounds = async ({ head, base }: { head: string; base: string }): Promise<void> => {
    const { parents } = await call<{ parents: { sha: string }[] }>("GET", `/git/commits/${head}`);
    if (parents.length !== 1 || parents[0]?.sha !== base) {
      throw new No("it isn't one commit on top of main");
    }
    const [was, is] = [await tree(base), await tree(head)];
    if ([...was.keys()].some((path) => !is.has(path))) throw new No("it deletes a file");
    for (const [path, entry] of is) {
      const old = was.get(path);
      if (old?.sha === entry.sha && old.mode === entry.mode) continue;
      if (!old && !rules.fresh?.includes(path)) throw new No("it adds a file");
      if (entry.mode !== "100644" || (old && old.mode !== "100644")) {
        throw new No("it changes a program or a link, or makes one");
      }
      const [before, after] = [await textOf(old), await textOf(entry)];
      const shape = rules.lines[path];
      if (shape !== undefined) {
        if (!old || !onlyChanges(shape, before, after)) {
          throw new No("it changes more in a file than it may");
        }
      } else if (!rules.words.some((pattern) => new RegExp(`^(?:${pattern})$`).test(path))) {
        throw new No("it changes a file it may not");
      } else if (frontmatter(before) !== frontmatter(after)) {
        throw new No("it changes a skill's frontmatter");
      } else if (commands(before).length || commands(after).length) {
        // Words around a command can wake it or run it twice, so the owner edits such a file by hand.
        throw new No("it changes a file with a command that would run by itself");
      }
    }
  };

  const checksPass = async (head: string): Promise<void> => {
    const until = now() + CHECKS_TAKE;
    for (;;) {
      const { check_runs: all, total_count: count } = await call<{
        total_count: number;
        check_runs: {
          name: string;
          status: string;
          conclusion: string | null;
          app: { slug: string };
        }[];
      }>("GET", `/commits/${head}/check-runs?per_page=100`);
      if (count > all.length) throw new No("it has too many checks to read");
      const ours = all.filter((run) => run.app.slug === "github-actions");
      // Two runs can share a name. All of them count, since nothing says which is the real one.
      const named = rules.checks.map((name) => ours.filter((run) => run.name === name));
      if (named.flat().some((run) => run.status === "completed" && run.conclusion !== "success")) {
        throw new No("a check failed");
      }
      if (named.every((some) => some.length && some.every((run) => run.conclusion === "success"))) {
        return;
      }
      if (now() > until) throw new No("the checks took too long");
      await sleep(pause);
    }
  };

  /**
   * Moves main to the commit itself, so that what lands is what was signed, to the letter. GitHub does
   * it only if main is still at the commit the owner saw. It's asked once: after an answer that got
   * lost, the owner may have taken the tap back.
   */
  const land = async ({ head, base }: { head: string; base: string }): Promise<void> => {
    const { node_id: repositoryId } = await call<{ node_id: string }>("GET", "");
    const main = { name: "refs/heads/main", beforeOid: base, afterOid: head, force: false };
    const variables = { input: { repositoryId, refUpdates: [main] } };
    const wrong = await ask("POST", `${api}/graphql`, { query: MOVE, variables })
      .then(async (response) => {
        const { data, errors } = (await response.json()) as {
          data?: { updateRefs?: object | null };
          errors?: { message: string }[];
        };
        return data?.updateRefs ? undefined : (errors?.[0]?.message ?? `status ${response.status}`);
      })
      .catch(String);
    if (wrong === undefined) return;
    console.error(`GitHub on moving main: ${wrong}`);
    for (let looks = 0; looks < 3; looks++) {
      await sleep(pause);
      const { status } = await call<{ status: string }>("GET", `/compare/${head}...main`);
      if (status === "identical" || status === "ahead") return;
    }
    throw new No("GitHub didn't move main to it");
  };

  try {
    const commits = await signed(TAP_LASTS);
    await inBounds(commits);
    await checksPass(commits.head);
    await signed(TAP_LASTS + CHECKS_TAKE + 5 * MINUTE); // anything may have moved in the meantime
    await land(commits);
    // GitHub marks it merged once it sees main there. Without its branch before that, it would only
    // read as closed. Leaving a branch behind harms nothing.
    for (let looks = 0; looks < 12; looks++) {
      const { merged_at: merged, head } = await pull();
      if (merged) {
        await call("DELETE", `/git/refs/heads/${head.ref}`).catch(() => {});
        break;
      }
      await sleep(pause);
    }
    return "merged";
  } catch (error) {
    if (!(error instanceof No)) throw error;
    const { body, state } = await pull();
    if (state === "open") {
      const words = `${body ?? ""}\n\n**Not merged:** ${error.message}.`;
      await call("PATCH", `/pulls/${number}`, { state: "closed", body: words });
    }
    return `not merged: ${error.message}`;
  }
}

/** Runs it with what GitHub gives a workflow. `folder` is where main keeps the owner's rules. */
export async function fromWorkflow(
  env: NodeJS.ProcessEnv,
  folder: URL,
  pause = 10_000,
): Promise<string> {
  const read = async (file: string | URL) => JSON.parse(await readFile(file, "utf8"));
  const { workflow_run: started } = (await read(env.GITHUB_EVENT_PATH ?? "")) as {
    workflow_run: { head_branch: string };
  };
  const means = {
    api: env.GITHUB_API_URL ?? "",
    repo: env.GITHUB_REPOSITORY ?? "",
    token: env.GITHUB_TOKEN ?? "",
    rules: (await read(new URL("owner.json", folder))) as Rules,
    rulesAt: env.RULES_AT ?? "",
    now: Date.now,
    pause,
  };
  const from = encodeURIComponent(`${means.repo.split("/")[0]}:${started.head_branch}`);
  // Only says which one to look at. Everything about it is checked, a second one from there too.
  const find = async () => {
    const response = await fetch(`${means.api}/repos/${means.repo}/pulls?state=open&head=${from}`, {
      headers: {
        accept: "application/vnd.github+json",
        authorization: `Bearer ${means.token}`,
      },
      redirect: "error",
      signal: AbortSignal.timeout(MINUTE),
    });
    return response.ok ? ((await response.json()) as Pull[])[0] : undefined;
  };
  for (let looks = 0; looks < 4; looks++) {
    const found = await find();
    if (found) return merge(found.number, means);
    await sleep(pause);
  }
  return "not merged: no open pull request comes from that branch";
}

/* node:coverage ignore next 5 */
if (import.meta.main) {
  const outcome = await fromWorkflow(process.env, new URL(".", import.meta.url));
  console.log(outcome);
  process.exitCode = outcome === "merged" ? 0 : 1;
}
