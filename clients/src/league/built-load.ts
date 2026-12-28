/** Reading how the league's teams were built from the server (issue #2206). */
import type { BuiltOut } from "../core/api.gen";
import {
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

export type LoadedBuilt = { readonly kind: "ok"; readonly built: BuiltOut } | Failure;

const ESPN_404 =
  "No moves from ESPN yet. The extension sends them after it reads your league on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

function looksLikeBuilt(body: unknown): body is BuiltOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.teams) && Array.isArray(value.weeks);
}

/** Each team's points by source. Never throws. */
export function loadBuilt(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedBuilt> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/built${mineQuery(platform, username)}`;
  return request<LoadedBuilt>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No week of this league has been played yet.");
      if (answer.status !== 200)
        return failure(answer.status, sent, platform === "sleeper" ? SLEEPER_404 : ESPN_404);
      const body = await answer.json();
      return looksLikeBuilt(body)
        ? { kind: "ok", built: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
