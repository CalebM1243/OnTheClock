/** Reading the league's awards shelf from the server (issue #2277). */
import type { AwardsOut } from "../core/api.gen";
import {
  ESPN_HISTORY_404,
  failure,
  LOAD_TIMEOUT_MS,
  lookBack409,
  mineQuery,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedAwards = { readonly kind: "ok"; readonly awards: AwardsOut } | Failure;

function looksLikeAwards(body: unknown): body is AwardsOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.teams) && Array.isArray(value.leaders);
}

/** Never throws. */
export function loadAwards(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedAwards> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/awards${mineQuery(platform, username)}`;
  return request<LoadedAwards>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No week of this league has finished yet.");
      if (answer.status !== 200)
        return failure(
          answer.status,
          sent,
          platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404,
        );
      const body = await answer.json();
      return looksLikeAwards(body)
        ? { kind: "ok", awards: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
