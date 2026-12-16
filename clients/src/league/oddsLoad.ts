/** Fetching a Sleeper league's weekly playoff odds (`GET .../playoff-odds`). */
import type { PlayoffOdds } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "./load";

export type LoadedOdds = { readonly kind: "ok"; readonly odds: PlayoffOdds } | Failure;

const UNEXPECTED = "The server's answer wasn't what this page expects.";

export function looksLikeOdds(body: unknown): body is PlayoffOdds {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.weeks) &&
    Array.isArray(value.teams) &&
    Array.isArray(value.swings) &&
    typeof value.playoffTeams === "number"
  );
}

export function loadPlayoffOdds(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  username: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedOdds> {
  const user = username === "" ? "" : `?user=${encodeURIComponent(username)}`;
  const path = `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/playoff-odds${user}`;
  return request<LoadedOdds>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        return {
          kind: "problem",
          message: "No regular-season week of this league has been played yet.",
        };
      }
      if (answer.status !== 200) {
        return failure(answer.status, sent, "That league wasn't found.");
      }
      const body = await answer.json();
      return looksLikeOdds(body)
        ? { kind: "ok", odds: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}
