/** Reading a league's record book from the server (issue #2202). */
import type { RecordBookOut } from "../core/api.gen";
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

export type LoadedRecords = { readonly kind: "ok"; readonly book: RecordBookOut } | Failure;

const ESPN_404 =
  "No games from ESPN yet. The extension sends them after it reads your league on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

function looksLikeBook(body: unknown): body is RecordBookOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.records) && Array.isArray(value.teamBests);
}

/** The records, from the games the Rivalries page is made of. Never throws. */
export function loadRecords(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedRecords> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/records${mineQuery(platform, username)}`;
  return request<LoadedRecords>(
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
      return looksLikeBook(body)
        ? { kind: "ok", book: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
