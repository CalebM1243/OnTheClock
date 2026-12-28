/** Every NFL game of the week (`GET /api/v1/nfl/games`). No league in it. Read-only. */
import type { NflGamesOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type Failure } from "./load";
import type { LeagueFetch } from "./load";

export type LoadedNfl = { readonly kind: "ok"; readonly games: NflGamesOut } | Failure;

const NOT_THERE = "We couldn't find this week's games. Try again in a few minutes.";

/** Never throws. */
export function loadNflGames(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedNfl> {
  return request<LoadedNfl>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/nfl/games",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as NflGamesOut | null;
      return Array.isArray(body?.games)
        ? { kind: "ok", games: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
