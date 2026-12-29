/** `GET /api/v1/preseason`: the summer's games, player by player. No league in it. */
import type { PreseasonOut } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
} from "../league/load";

export type LoadedPreseason = { readonly kind: "ok"; readonly games: PreseasonOut } | Failure;

const NOT_THERE = "We couldn't read the preseason games. Try again in a few minutes.";

/** Never throws. */
export function loadPreseason(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedPreseason> {
  return request<LoadedPreseason>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/preseason",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as PreseasonOut | null;
      return Array.isArray(body?.lines) && Array.isArray(body.satOut)
        ? { kind: "ok", games: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
