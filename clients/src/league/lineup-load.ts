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
  SLEEPER_404,
  staleFrom,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";
import { seasonOverOf } from "./season-over";

export type LoadedLineup = { readonly kind: "ok"; readonly lineup: LineupOut } | Failure;

/** `username` (Sleeper) says whose team it is. Never throws. */
export function loadLineup(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedLineup> {
  const path = lineupPath(platform, leagueId, username);
  const ok = (body: unknown): LoadedLineup | null =>
    looksLikeLineup(body) ? { kind: "ok", lineup: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok, timeoutMs);
}

/** The lineup's address; `part` is what stands behind it for another page of the same week. */
export function lineupPath(
  platform: Platform,
  leagueId: string,
  username: string | null,
  part = "",
): string {
  const user =
    platform === "sleeper" && username !== null ? `?user=${encodeURIComponent(username)}` : "";
  return `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/lineup${part}${user}`;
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
): Promise<T | Failure> {
  return request<T | Failure>(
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
        return failure(answer.status, sent, platform === "espn" ? ESPN_404 : SLEEPER_404);
      }
      return ok(await answer.json()) ?? { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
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
