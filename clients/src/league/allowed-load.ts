/** Fetching what defenses give up (`GET /api/v1/{platform}/leagues/{league}/allowed`).
 * Read-only; never throws. The refusals are the Lineup tab's. */
import type { AllowedOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { askLineups, type LineupFailure } from "./lineup-load";

export type LoadedAllowed = { readonly kind: "ok"; readonly found: AllowedOut } | LineupFailure;

function looksLikeAllowed(body: unknown): body is AllowedOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.week === "number" && Array.isArray(value.positions);
}

export function loadAllowed(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
): Promise<LoadedAllowed> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/allowed`;
  const ok = (body: unknown): LoadedAllowed | null =>
    looksLikeAllowed(body) ? { kind: "ok", found: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok);
}
