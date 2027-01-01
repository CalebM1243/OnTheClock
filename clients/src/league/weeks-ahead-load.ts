/**
 * Fetching the weeks still to come (`GET /api/v1/{platform}/leagues/{league}/weeks-ahead`,
 * docs/WAIVERS.md). Read-only; never throws. The refusals are the Lineup tab's.
 */
import type { WeeksAheadAnswer } from "../core/api.gen";
import { mineQuery, type LeagueFetch, type Platform } from "./load";
import { askLineups, type LineupFailure } from "./lineup-load";

export type LoadedWeeks = { readonly kind: "ok"; readonly ahead: WeeksAheadAnswer } | LineupFailure;

export function loadWeeksAhead(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | undefined,
  timeoutMs?: number,
): Promise<LoadedWeeks> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/weeks-ahead${mineQuery(platform, username)}`;
  const ok = (body: unknown): LoadedWeeks | null =>
    looksLikeWeeks(body) ? { kind: "ok", ahead: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok, timeoutMs);
}

export function looksLikeWeeks(body: unknown): body is WeeksAheadAnswer {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    Array.isArray(value.weeks) &&
    value.weeks.every((week: unknown) => {
      if (typeof week !== "object" || week === null) return false;
      const w = week as Record<string, unknown>;
      return (
        typeof w.week === "number" &&
        typeof w.points === "number" &&
        Array.isArray(w.byes) &&
        Array.isArray(w.open) &&
        Array.isArray(w.lineup)
      );
    })
  );
}
