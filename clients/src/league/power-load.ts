/**
 * Fetching a league's weekly power rankings
 * (`GET /api/v1/{sleeper|espn}/leagues/{league}/power`). Never throws.
 */
import type { PowerRankings } from "../core/api.gen";
import { startsOnceOf } from "./season-over";
import {
  ESPN_HISTORY_404,
  LOAD_TIMEOUT_MS,
  mineQuery,
  SLEEPER_404,
  UNEXPECTED,
  failure,
  request,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedPower = { readonly kind: "ok"; readonly power: PowerRankings } | Failure;

export function loadPower(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  username?: string,
): Promise<LoadedPower> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/power${mineQuery(platform, username)}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedPower>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const starts = await startsOnceOf(answer);
        if (starts !== null) return { kind: "stale", message: starts, waiting: true };
        return { kind: "problem", message: "No week of this league has been played yet." };
      }
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikePower(body)
        ? { kind: "ok", power: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export function looksLikePower(body: unknown): body is PowerRankings {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    typeof value.week === "number" &&
    Array.isArray(value.teams) &&
    value.teams.every(
      (t: unknown) =>
        typeof t === "object" &&
        t !== null &&
        typeof (t as Record<string, unknown>).rank === "number" &&
        typeof (t as Record<string, unknown>).name === "string" &&
        typeof (t as Record<string, unknown>).blurb === "string" &&
        Array.isArray((t as Record<string, unknown>).history),
    )
  );
}
