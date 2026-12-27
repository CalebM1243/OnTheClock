/**
 * The players a person follows in a league (`/followed`): the list, and following or
 * unfollowing one. The list is kept for the visit and shared: the Waivers card and the
 * player view hear of each other's changes. Works nothing out.
 */
import type { FollowedAnswer } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import type { Asking } from "./find-player";
import { LOAD_TIMEOUT_MS, request } from "./load";

export type FollowedRead =
  { readonly kind: "ok"; readonly answer: FollowedAnswer } | { readonly kind: "failed" };

function path(asking: Asking, playerId?: string): string {
  const { platform, leagueId, username } = asking;
  const one = playerId === undefined ? "" : `/${encodeURIComponent(playerId)}`;
  const user =
    platform === "sleeper" && username !== null
      ? `?user=${encodeURIComponent(username.trim())}`
      : "";
  return `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/followed${one}${user}`;
}

/** A list is one account's, so the key is part of what it is kept under. */
const keptKey = (asking: Asking): string => `${asking.token}\n${asking.serverUrl}${path(asking)}`;
const kept = new Map<string, FollowedAnswer>();
const heard = new Set<() => void>();
/** Followed and saved, with no list read since: he is followed, whatever the kept list says. */
const unread = new Map<string, Set<string>>();

function keep(asking: Asking, answer: FollowedAnswer): void {
  kept.set(keptKey(asking), answer);
  for (const tell of heard) tell();
}

/** Called whenever a kept list changes; returns the way to stop. */
export function onFollowed(tell: () => void): () => void {
  heard.add(tell);
  return () => void heard.delete(tell);
}

/** The list as last read on this visit, or null. */
export function keptFollowed(asking: Asking): FollowedAnswer | null {
  return kept.get(keptKey(asking)) ?? null;
}

/** Whether he is followed, or null where no list has been read on this visit. */
export function isFollowed(asking: Asking, playerId: string): boolean | null {
  const list = keptFollowed(asking);
  if (list === null) return null;
  if (unread.get(keptKey(asking))?.has(playerId) === true) return true;
  return list.players.some((row) => row.player.playerId === playerId);
}

function isAnswer(body: unknown): body is FollowedAnswer {
  return Array.isArray((body as Partial<FollowedAnswer> | null)?.players);
}

/** Reads the list and keeps a good answer. A lost read leaves what was kept. */
export async function loadFollowed(asking: Asking): Promise<FollowedRead> {
  const { fetch, serverUrl, token } = asking;
  const got = await request<FollowedRead>(
    fetch,
    serverUrl,
    token,
    path(asking),
    async (answer) => {
      const body: unknown = answer.status === 200 ? await answer.json().catch(() => null) : null;
      return isAnswer(body) ? { kind: "ok", answer: body } : { kind: "failed" };
    },
    LOAD_TIMEOUT_MS,
  );
  if (got.kind !== "ok") return { kind: "failed" };
  unread.delete(keptKey(asking));
  keep(asking, got.answer);
  return got;
}

const NOT_SAVED = "That didn't save. Check your internet and try again.";

/** Follows or unfollows him. Null when it saved, else why not, in words. */
export async function setFollowed(
  asking: Asking,
  playerId: string,
  follow: boolean,
): Promise<string | null> {
  const got = await ask(
    asking.fetch,
    asking.serverUrl,
    asking.token,
    path(asking, playerId),
    { method: follow ? "PUT" : "DELETE" },
    LOAD_TIMEOUT_MS,
    async (answer) => {
      if (answer.status === 204) return null;
      // The server's own words for the one refusal a person can do something about.
      const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
      return answer.status === 409 && typeof body?.detail === "string" ? body.detail : NOT_SAVED;
    },
  );
  if (unanswered(got)) return NOT_SAVED;
  if (got !== null) return got;
  if (follow) {
    const key = keptKey(asking);
    unread.set(key, (unread.get(key) ?? new Set()).add(playerId));
    // His row's numbers come with the next read.
    await loadFollowed(asking);
  } else {
    forgetOne(asking, playerId);
  }
  return null;
}

/** A removed one is gone from the list at once. */
function forgetOne(asking: Asking, playerId: string): void {
  unread.get(keptKey(asking))?.delete(playerId);
  const before = keptFollowed(asking);
  if (before === null) return;
  const players = before.players.filter((row) => row.player.playerId !== playerId);
  keep(asking, { ...before, players });
}

/** Forgets every kept list (tests start clean). */
export function forgetFollowed(): void {
  kept.clear();
  unread.clear();
}
