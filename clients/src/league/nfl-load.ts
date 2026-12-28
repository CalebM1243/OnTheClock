/** Every NFL game of the week (`GET /api/v1/nfl/games`). No league in it. Read-only. */
import type { NflBoxOut, NflGamesOut } from "../core/api.gen";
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

export type LoadedBox = { readonly kind: "ok"; readonly box: NflBoxOut } | Failure;

const NO_GAME = "We couldn't find that game. It may be from another week.";

/** One game's players (`GET /api/v1/nfl/games/{week}/{home}`). `league`: whose scoring the
 * points are in, when one is chosen. Never throws. */
export function loadNflBox(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  game: { readonly week: number; readonly home: string },
  league: { readonly platform: string; readonly id: string } | null,
): Promise<LoadedBox> {
  const asked =
    league === null
      ? ""
      : `?${new URLSearchParams({ platform: league.platform, league: league.id })}`;
  return request<LoadedBox>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/nfl/games/${game.week}/${encodeURIComponent(game.home)}${asked}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NO_GAME);
      const body = (await answer.json()) as NflBoxOut | null;
      return Array.isArray(body?.clubs) && typeof body.game === "object"
        ? { kind: "ok", box: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
