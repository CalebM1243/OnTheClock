/** Reading the league's waiver results from the server (issue #2203, Sleeper only). */
import type { ClaimsNightOut } from "../core/api.gen";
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
} from "./load";

export type LoadedClaims = { readonly kind: "ok"; readonly night: ClaimsNightOut } | Failure;

function looksLikeNight(body: unknown): body is ClaimsNightOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.runs) && typeof value.week === "number";
}

/** One week's runs; `week` null: the latest. Never throws. */
export function loadClaims(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  week: number | null,
  username?: string,
): Promise<LoadedClaims> {
  const mine = mineQuery("sleeper", username);
  const asked = week === null ? "" : `${mine === "" ? "?" : "&"}week=${week}`;
  const path = `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/claims${mine}${asked}`;
  return request<LoadedClaims>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409)
        return lookBack409(answer, "No week of this league has been played yet.");
      if (answer.status !== 200) return failure(answer.status, sent, SLEEPER_404);
      const body = await answer.json();
      return looksLikeNight(body)
        ? { kind: "ok", night: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
