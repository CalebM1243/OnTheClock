/** Reading a league's past drafts from the server (issue #2715): Sleeper's from its earlier
 * seasons, ESPN's from the drafts this person shared. */
import type { PastDrafts } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  mineQuery,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedPastDrafts = { readonly kind: "ok"; readonly past: PastDrafts } | Failure;

export function looksLikePastDrafts(body: unknown): body is PastDrafts {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.seasons) && Array.isArray(value.notes);
}

/** Every finished season's draft with how it turned out. Never throws. */
export function loadPastDrafts(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedPastDrafts> {
  const league = encodeURIComponent(leagueId);
  const path = `/api/v1/${platform}/leagues/${league}/past-drafts${mineQuery(platform, username)}`;
  return request<LoadedPastDrafts>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200)
        return failure(answer.status, sent, platform === "sleeper" ? SLEEPER_404 : UNEXPECTED);
      const body = await answer.json();
      return looksLikePastDrafts(body)
        ? { kind: "ok", past: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
