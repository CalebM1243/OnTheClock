/** Reading a league's history from the server (issue #1410). */
import type { HistoryOut } from "../core/api.gen";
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

export type LoadedHistory = { readonly kind: "ok"; readonly history: HistoryOut } | Failure;

const ESPN_404 =
  "No games from ESPN yet. The extension sends them after it reads your league on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

export function looksLikeHistory(body: unknown): body is HistoryOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.champions) && Array.isArray(value.records);
}

/** Champions and all-time records, from the games the Rivalries page is made of. Never
 * throws. */
export function loadHistory(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedHistory> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/history${mineQuery(platform, username)}`;
  return request<LoadedHistory>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No game of this league has been played yet.");
      if (answer.status !== 200)
        return failure(answer.status, sent, platform === "sleeper" ? SLEEPER_404 : ESPN_404);
      const body = await answer.json();
      return looksLikeHistory(body)
        ? { kind: "ok", history: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
