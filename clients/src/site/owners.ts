/**
 * Who has each player in a league (`GET /api/v1/{sleeper|espn}/leagues/{id}/owners`), for
 * pages that mark players on the client (issue #2262). Ask about the ids on the page: a
 * player who isn't in the map is not known, and is never to be shown as free. An answer is
 * kept a minute. Never throws.
 */
import type { LeagueOwners, PlayerOwner } from "../core/api.gen";
import { ask, type AskInit } from "../core/ask";

export type OwnersFetch = (
  url: string,
  init: AskInit<"GET">,
) => Promise<{ readonly status: number; json(): Promise<unknown> }>;

export interface OwnersOf {
  readonly fetch: OwnersFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  /** The Sleeper username, which says which team is yours; ESPN's read says it itself. */
  readonly user?: string;
}

/** The most ids the server takes in one question. */
export const MOST_IDS = 300;
export const KEPT_MS = 60_000;
const TIMEOUT_MS = 15_000;

interface Held {
  readonly at: number;
  readonly answer: Promise<LeagueOwners | null>;
}

const kept = new Map<string, Held>();

export function forgetOwners(): void {
  kept.clear();
}

function isAnswer(body: unknown): body is LeagueOwners {
  const players = (body as Partial<LeagueOwners> | null)?.players;
  return typeof players === "object" && players !== null;
}

async function one(of: OwnersOf, path: string): Promise<LeagueOwners | null> {
  const got = await ask(of.fetch, of.serverUrl, of.token, path, {}, TIMEOUT_MS, async (answer) => {
    const body: unknown = await answer.json().catch(() => null);
    return answer.status === 200 && isAnswer(body) ? body : null;
  });
  return got === null || "noAnswer" in got ? null : got;
}

function path(of: OwnersOf, ids: readonly string[]): string {
  const query = new URLSearchParams({ ids: ids.join(",") });
  if (of.platform === "sleeper") query.set("user", of.user ?? "");
  return `/api/v1/${of.platform}/leagues/${encodeURIComponent(of.leagueId)}/owners?${query.toString()}`;
}

function question(of: OwnersOf, ids: readonly string[]): Promise<LeagueOwners | null> {
  const asked = path(of, ids);
  const key = `${of.serverUrl}\n${of.token}\n${asked}`;
  const held = kept.get(key);
  if (held !== undefined && Date.now() - held.at < KEPT_MS) return held.answer;
  const answer = one(of, asked);
  kept.set(key, { at: Date.now(), answer });
  // A failure is not worth keeping: the next look asks again.
  void answer.then((got) => got === null && kept.delete(key));
  return answer;
}

export async function loadOwners(
  of: OwnersOf,
  ids: readonly string[],
): Promise<ReadonlyMap<string, PlayerOwner>> {
  const wanted = [...new Set(ids)].sort();
  const parts = Array.from({ length: Math.ceil(wanted.length / MOST_IDS) }, (_, i) =>
    wanted.slice(i * MOST_IDS, (i + 1) * MOST_IDS),
  );
  const answers = await Promise.all(parts.map((part) => question(of, part)));
  const found = new Map<string, PlayerOwner>();
  for (const answer of answers) {
    for (const [id, owner] of Object.entries(answer?.players ?? {})) {
      if (owner !== undefined) found.set(id, owner);
    }
  }
  return found;
}
