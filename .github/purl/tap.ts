// The owner's tap: a passkey's signature over the one commit they were shown. The Sprite makes the
// question and passes the answer on, and the watched repo's own workflow (merge.ts) checks it. This
// file is copied there, so it needs nothing but Node.

import { createHash, createPublicKey, verify } from "node:crypto";

export interface Owner {
  /** Where the sweater's page lives. A passkey answers for one address only. */
  origin: string;
  /** The owner's passkeys: the public half, as the browser gave it. */
  keys: { id: string; x: string; y: string }[];
}

/** What a browser hands back when a passkey signs, each part as base64url. */
export interface Assertion {
  id: string;
  clientData: string;
  authenticator: string;
  signature: string;
}

export interface Tap {
  repo: string;
  /** The commit main was at. */
  base: string;
  /** The commit the owner was shown, whose only parent is `base`. */
  head: string;
  at: string;
}

const sha256 = (data: string | Buffer) => createHash("sha256").update(data).digest();
const bytes = (text: string) => Buffer.from(text, "base64url");

/** Each kind of question starts with its own words, so an answer to one is never one to another. */
export const mergeChallenge = ({ repo, base, head, at }: Tap): string =>
  sha256(["purl-request merge 1", repo, base, head, at].join("\n")).toString("base64url");
export const unlockChallenge = (nonce: string): string =>
  sha256(["purl-request unlock 1", nonce].join("\n")).toString("base64url");

const PRESENT = 0x01;
const VERIFIED = 0x04;

/** Why this isn't the owner's answer to `challenge`, or nothing when it is. */
export function wrongWith(
  { id, clientData, authenticator, signature }: Assertion,
  challenge: string,
  owner: Owner,
): string | undefined {
  const key = owner.keys.find((k) => k.id === id);
  if (!key) return "it isn't signed with one of the owner's passkeys";
  let said: Record<string, unknown>;
  try {
    said = Object(JSON.parse(bytes(clientData).toString())) as Record<string, unknown>;
  } catch {
    return "it can't be read";
  }
  if (said.type !== "webauthn.get") return "it isn't an answer to a question";
  if (said.challenge !== challenge) return "it answers another question";
  if (said.origin !== owner.origin || said.crossOrigin === true) return "it's from another page";
  const about = bytes(authenticator);
  if (about.length < 37 || !about.subarray(0, 32).equals(sha256(new URL(owner.origin).hostname))) {
    return "it's for another site";
  }
  const flags = about[32] ?? 0;
  if (!(flags & PRESENT) || !(flags & VERIFIED)) return "nobody was there to confirm it";
  const jwk = { kty: "EC", crv: "P-256", x: key.x, y: key.y };
  const signed = Buffer.concat([about, sha256(bytes(clientData))]);
  const good = verify(
    "sha256",
    signed,
    createPublicKey({ key: jwk, format: "jwk" }),
    bytes(signature),
  );
  return good ? undefined : "its signature is wrong";
}

const MARK = "purl-tap";

/** The tap as it travels in a pull request's words. */
export function written(tap: Tap, assertion: Assertion): string {
  return `\`\`\`${MARK}\n${JSON.stringify({ ...tap, ...assertion })}\n\`\`\``;
}

const FIELDS = ["repo", "base", "head", "at", "id", "clientData", "authenticator", "signature"];

/** The one tap in a pull request's words. Two are as good as none. */
export function tapIn(words: string): (Tap & Assertion) | undefined {
  const found = [...words.matchAll(/^```purl-tap\r?\n(.*?)\r?\n```$/gm)];
  if (found.length !== 1) return undefined;
  try {
    const tap = JSON.parse(found[0]?.[1] ?? "") as Record<string, unknown>;
    return FIELDS.every((f) => typeof tap[f] === "string")
      ? (tap as unknown as Tap & Assertion)
      : undefined;
  } catch {
    return undefined;
  }
}
