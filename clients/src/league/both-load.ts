/** Both lineups of this week's matchup (`GET .../lineup/matchup`, docs/LINEUP.md). Read-only. */
import type { MatchupOut } from "../core/api.gen";
import { askLineups } from "./lineup-load";
import { bothPath } from "./paths";
import type { Failure, LeagueFetch, Platform } from "./load";

export type LoadedBoth = { readonly kind: "ok"; readonly both: MatchupOut } | Failure;

/** `username` (Sleeper) says whose team it is; `team`, another team's game. Never throws. */
export function loadBoth(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
  team: string | null = null,
): Promise<LoadedBoth> {
  const path = bothPath(platform, leagueId, username, team);
  return askLineups<LoadedBoth>(fetchFn, baseUrl, token, platform, path, (body) =>
    looksLikeBoth(body) ? { kind: "ok", both: body } : null,
  );
}

const isSide = (value: unknown): boolean =>
  typeof value === "object" &&
  value !== null &&
  Array.isArray((value as { bench?: unknown }).bench);

export function looksLikeBoth(body: unknown): body is MatchupOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.seats) && isSide(value.mine) && isSide(value.theirs);
}
