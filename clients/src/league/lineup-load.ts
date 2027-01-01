/**
 * The Lineup tab's one call (`GET /api/v1/{platform}/leagues/{league}/lineup`,
 * docs/LINEUP.md). Read-only. No browser globals here: the page passes its own `fetch`.
 */
import type { LineupOut } from "../core/api.gen";
import {
  ESPN_404,
  ESPN_REOPEN,
  failure,
  LOAD_TIMEOUT_MS,
  request,
  notFoundText,
  staleFrom,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";
import { SERVER_OFF } from "../core/host-answer";
import { lineupPath } from "./paths";
import { seasonOverOf } from "./season-over";
import { unreachedWords } from "./stale-lineup";

export type LineupFailure = Failure & {
  /** Why a server error happened, in words for above a kept lineup. */
  readonly why?: string;
  /** The league is gone: nothing kept of it may stay on screen. */
  readonly gone?: boolean;
};

export type LoadedLineup = { readonly kind: "ok"; readonly lineup: LineupOut } | LineupFailure;

/** `username` (Sleeper) says whose team it is. `fresh` (Sleeper): past every kept copy, to
 * see a change just made there. Never throws. */
export function loadLineup(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
  timeoutMs = LOAD_TIMEOUT_MS,
  fresh = false,
): Promise<LoadedLineup> {
  const past = fresh && platform === "sleeper" ? "&refresh=true" : "";
  const path = `${lineupPath(platform, leagueId, username)}${past}`;
  const ok = (body: unknown): LoadedLineup | null =>
    looksLikeLineup(body) ? { kind: "ok", lineup: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok, timeoutMs);
}

/** What both lineup routes answer, refusals and all; `ok` reads a good answer's body, `null`
 * when it isn't one. */
export function askLineups<T>(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  path: string,
  ok: (body: unknown) => T | null,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<T | LineupFailure> {
  return request<T | LineupFailure>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        if (platform === "espn") {
          const over = await seasonOverOf(answer);
          return over !== null
            ? { kind: "stale", message: over, over: true }
            : { kind: "stale", message: ESPN_REOPEN };
        }
        return staleFrom(await answer.json().catch(() => null));
      }
      if (answer.status !== 200) {
        return lineupFailure(answer, sent, notFoundText(platform, ESPN_404));
      }
      return ok(await answer.json()) ?? { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

async function lineupFailure(
  answer: { readonly status: number; json: () => Promise<unknown> },
  sent: string,
  notFound: string,
): Promise<LineupFailure> {
  const failed = failure(answer.status, sent, notFound);
  if (failed.kind !== "problem") return failed;
  if (answer.status === 404) return { ...failed, gone: true };
  const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
  const why =
    failed.message === SERVER_OFF ? SERVER_OFF : unreachedWords(answer.status, body?.detail);
  return { ...failed, why };
}

export function looksLikeLineup(body: unknown): body is LineupOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    Array.isArray(value.holes) &&
    Array.isArray(value.changes) &&
    Array.isArray(value.closeCalls) &&
    Array.isArray(value.best) &&
    Array.isArray(value.notes)
  );
}
