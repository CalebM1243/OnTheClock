/**
 * "Share past drafts" on an ESPN league page: the only thing that makes the server keep
 * a league's past drafts (`api/share.py`). (A league page's last reads, with this season's
 * draft, are kept for 7 days to show the page again, never for predictions.) Nothing here runs until the person asks.
 *
 * The content script (`espn-share-panel.ts`) reads the league it is on with the person's
 * own ESPN login, only if one of its teams is theirs, and hands the finished drafts to
 * the worker, which holds the server's address and token. No team, manager or league
 * name is sent. One league at a time: the one on the page.
 */
import { UNREACHABLE, errorText } from "../core/words";
import { hostAnswered, SERVER_OFF } from "../core/host-answer";
import type { Digest, Json } from "../core/espn";
import { leagueViewsUrl, ownTeam, type LeaguePage } from "../core/espn-waivers";
import { readScouting, type ReadJson } from "./espn-scouting";

export const SHARE_MESSAGE = "ontheclock-espn-share";
/** A share saves several drafts and may wait for the server's player list. */
export const SHARE_TIMEOUT_MS = 30_000;

export type ShareAction = "status" | "share" | "delete";

export interface ShareSnapshot {
  readonly season: number;
  readonly seasons: readonly Json[];
  /** Which words of the consent box the person agreed to (espn-share-panel.ts). */
  readonly wording?: number;
}

export interface ShareRequest {
  readonly kind: typeof SHARE_MESSAGE;
  readonly action: ShareAction;
  readonly leagueId: string;
  /** For `share` only. */
  readonly snapshot?: ShareSnapshot;
}

export type ShareAnswer =
  | {
      readonly ok: true;
      readonly shared: boolean;
      readonly seasons: readonly string[];
      readonly notes: readonly string[];
    }
  | { readonly ok: false; readonly problem: string };

/** A message from our own panel, or null. */
export function shareMessage(message: unknown): ShareRequest | null {
  if (typeof message !== "object" || message === null) return null;
  const value = message as Record<string, unknown>;
  if (value.kind !== SHARE_MESSAGE) return null;
  if (typeof value.leagueId !== "string" || !/^\d{1,12}$/.test(value.leagueId)) return null;
  if (value.action === "share") {
    if (typeof value.snapshot !== "object" || value.snapshot === null) return null;
  } else if (value.action !== "status" && value.action !== "delete") {
    return null;
  }
  return value as unknown as ShareRequest;
}

/** A season's league without its names (the server needs none of them to save it). */
export function withoutNames(season: Json): Json {
  const league = { ...(season.league as Json) };
  const settings = { ...(league.settings as Json) };
  delete settings.name;
  league.settings = settings;
  if (Array.isArray(league.teams)) {
    league.teams = (league.teams as Json[]).map((team) => {
      const kept = { ...team };
      delete kept.name;
      delete kept.abbrev;
      delete kept.location;
      delete kept.nickname;
      return kept;
    });
  }
  return { ...season, league };
}

/** The finished drafts of the league on the page, or why they can't be shared. */
export async function readShare(
  page: LeaguePage,
  swid: string | null,
  read: ReadJson,
  digest: Digest,
): Promise<{ snapshot: ShareSnapshot } | { problem: string }> {
  const league = await read(leagueViewsUrl(page), {});
  if (league === null) {
    return { problem: "Couldn't read this league from ESPN. Are you signed in to ESPN?" };
  }
  if (ownTeam(league, swid) === null) {
    return { problem: "You can only share a league you have a team in." };
  }
  const made = await readScouting(page, read, digest);
  if ("problem" in made) return { problem: `Nothing was shared: ${made.problem}.` };
  const seasons = made.snapshot.seasons.map(withoutNames);
  if (seasons.length === 0) {
    return { problem: "Nothing was shared: ESPN shows no finished draft for this league yet." };
  }
  return { snapshot: { season: made.snapshot.season, seasons } };
}

export type ShareFetch = (
  url: string,
  init: {
    method: "GET" | "POST" | "DELETE";
    headers: Record<string, string>;
    body?: string;
    signal: AbortSignal;
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

function texts(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** Do what the panel asked (in the worker). Never throws. */
export async function callShare(
  server: { ok: true; url: string; token: string } | { ok: false; problem: string },
  request: ShareRequest,
  fetchFn: ShareFetch,
  timeoutMs = SHARE_TIMEOUT_MS,
): Promise<ShareAnswer> {
  if (!server.ok) return { ok: false, problem: server.problem };
  const method = { status: "GET", share: "POST", delete: "DELETE" } as const;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const reply = await fetchFn(`${server.url}/api/v1/espn/leagues/${request.leagueId}/share`, {
      method: method[request.action],
      headers: {
        ...(request.action === "share" ? { "Content-Type": "application/json" } : {}),
        ...(server.token === "" ? {} : { Authorization: `Bearer ${server.token}` }),
      },
      ...(request.action === "share" ? { body: JSON.stringify(request.snapshot) } : {}),
      signal: controller.signal,
    });
    if (reply.status === 204) return { ok: true, shared: false, seasons: [], notes: [] };
    if (await hostAnswered(reply)) return { ok: false, problem: SERVER_OFF };
    const body = (await reply.json().catch(() => null)) as Record<string, unknown> | null;
    if (reply.status === 200 && body !== null && typeof body.shared === "boolean") {
      return {
        ok: true,
        shared: body.shared,
        seasons: texts(body.seasons),
        notes: texts(body.notes),
      };
    }
    if (reply.status === 401) {
      return { ok: false, problem: "Sign in on the Handcuff settings page first." };
    }
    const detail = body?.detail;
    return {
      ok: false,
      problem: typeof detail === "string" ? detail.slice(0, 300) : errorText(reply.status),
    };
  } catch {
    return { ok: false, problem: UNREACHABLE };
  } finally {
    clearTimeout(timer);
  }
}
