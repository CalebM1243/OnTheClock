/**
 * Fetching a league's rules (`GET /api/v1/{platform}/leagues/{league}/rules`,
 * league_rules.py). Read-only; never throws. The refusals are the Lineup tab's.
 */
import type { LeagueRulesAnswer } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { askLineups, type LineupFailure } from "./lineup-load";

export type LoadedRules =
  { readonly kind: "ok"; readonly rules: LeagueRulesAnswer } | LineupFailure;

export function loadRules(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs?: number,
): Promise<LoadedRules> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/rules`;
  const ok = (body: unknown): LoadedRules | null =>
    looksLikeRules(body) ? { kind: "ok", rules: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok, timeoutMs);
}

export function looksLikeRules(body: unknown): body is LeagueRulesAnswer {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.different) &&
    Array.isArray(value.groups) &&
    Array.isArray(value.dates) &&
    value.groups.every(
      (group: unknown) =>
        typeof group === "object" &&
        group !== null &&
        Array.isArray((group as Record<string, unknown>).rows),
    )
  );
}
