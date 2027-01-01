/** `GET /api/v1/rookies`: this season's rookies for a scoring and a number of teams. */
import type { RookiesOut } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
} from "../league/load";

export type LoadedRookies = { readonly kind: "ok"; readonly list: RookiesOut } | Failure;

const NOT_THERE = "We couldn't list the rookies. Try again in a few minutes.";

/** Never throws. */
export function loadRookies(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  format: { readonly scoring: string; readonly teams: number },
): Promise<LoadedRookies> {
  const q = new URLSearchParams({ scoring: format.scoring, teams: String(format.teams) });
  return request<LoadedRookies>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/rookies?${q.toString()}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as RookiesOut | null;
      return Array.isArray(body?.players) && Array.isArray(body.unnumbered)
        ? { kind: "ok", list: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
