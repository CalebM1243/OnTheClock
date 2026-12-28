/** A league's newest adds, drops and trades (`GET /api/v1/{site}/leagues/{id}/activity`). */
import type { LeagueActivity } from "../core/api.gen";
import {
  ESPN_HISTORY_404,
  failure,
  LOAD_TIMEOUT_MS,
  lookBack409,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedActivity = { readonly kind: "ok"; readonly activity: LeagueActivity } | Failure;

/** Never throws. */
export function loadActivity(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedActivity> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/activity`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedActivity>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No week of this league has been played yet.");
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = (await answer.json()) as { moves?: unknown } | null;
      return Array.isArray(body?.moves)
        ? { kind: "ok", activity: body as LeagueActivity }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}
