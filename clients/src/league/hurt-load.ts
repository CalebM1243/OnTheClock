/** Fetching who is hurt (`GET /api/v1/{platform}/leagues/{league}/hurt`). Read-only; never
 * throws. The refusals are the Lineup tab's. */
import type { HurtOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { askLineups, type LineupFailure } from "./lineup-load";

export type LoadedHurt = { readonly kind: "ok"; readonly found: HurtOut } | LineupFailure;

function looksLikeHurt(body: unknown): body is HurtOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.week === "number" && Array.isArray(value.players);
}

export function loadHurt(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
): Promise<LoadedHurt> {
  const user =
    platform === "sleeper" && username !== null
      ? `?user=${encodeURIComponent(username.trim())}`
      : "";
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/hurt${user}`;
  const ok = (body: unknown): LoadedHurt | null =>
    looksLikeHurt(body) ? { kind: "ok", found: body } : null;
  return askLineups(fetchFn, baseUrl, token, platform, path, ok);
}
