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
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";
import { seasonOverOf } from "./season-over";

export type LoadedLineup = { readonly kind: "ok"; readonly lineup: LineupOut } | Failure;

export const LINEUP_409 = "Lineup advice is for leagues in the regular season.";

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
  const user =
    platform === "sleeper" && username !== null ? `?user=${encodeURIComponent(username)}` : "";
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/lineup${user}`;
  return request<LoadedLineup>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const over = await seasonOverOf(answer);
        if (over !== null) return { kind: "stale", message: over, over: true };
        return platform === "espn"
          ? { kind: "stale", message: ESPN_REOPEN }
          : { kind: "problem", message: LINEUP_409 };
      }
      if (answer.status !== 200) {
        return failure(answer.status, sent, platform === "espn" ? ESPN_404 : SLEEPER_404);
      }
      const body = await answer.json();
      return looksLikeLineup(body)
        ? { kind: "ok", lineup: body }
        : { kind: "problem", message: UNEXPECTED };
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
