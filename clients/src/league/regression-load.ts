/**
 * Fetching a Sleeper league's sell-high and buy-low flags
 * (`GET /api/v1/sleeper/leagues/{league}/regression?user=`). Never throws.
 */
import type { RegressionCardOut } from "../core/api.gen";
import {
  LOAD_TIMEOUT_MS,
  SLEEPER_404,
  UNEXPECTED,
  failure,
  request,
  type Failure,
  type LeagueFetch,
} from "./load";

export type LoadedRegression =
  | { readonly kind: "ok"; readonly card: RegressionCardOut }
  | { readonly kind: "not-yet"; readonly message: string }
  | Failure;

export function loadRegression(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  username: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedRegression> {
  const path =
    `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/regression` +
    `?user=${encodeURIComponent(username.trim())}`;
  return request<LoadedRegression>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        return {
          kind: "not-yet",
          message: "Flags start in week 5 of the regular season, once 4 games have been played.",
        };
      }
      if (answer.status !== 200) return failure(answer.status, sent, SLEEPER_404);
      const body = await answer.json();
      return looksLikeRegression(body)
        ? { kind: "ok", card: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

function looksLikeFlag(value: unknown): boolean {
  if (typeof value !== "object" || value === null) return false;
  const f = value as Record<string, unknown>;
  return (
    (f.kind === "sell" || f.kind === "buy") &&
    typeof f.name === "string" &&
    typeof f.position === "string" &&
    typeof f.teamName === "string" &&
    typeof f.games === "number" &&
    typeof f.pointsPerGame === "number" &&
    typeof f.formPerGame === "number" &&
    typeof f.restOfSeason === "number"
  );
}

export function looksLikeRegression(body: unknown): body is RegressionCardOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    typeof value.weeksLeft === "number" &&
    typeof value.pastDeadline === "boolean" &&
    (value.prior === "preseason" || value.prior === "current") &&
    typeof value.gap === "number" &&
    Array.isArray(value.sell) &&
    value.sell.every(looksLikeFlag) &&
    Array.isArray(value.buy) &&
    value.buy.every(looksLikeFlag) &&
    typeof value.measured === "object" &&
    value.measured !== null
  );
}
