/** Reading a Sleeper league's past drafts from the server (issue #2715). */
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
  leagueId: string,
  username?: string,
): Promise<LoadedPastDrafts> {
  const path = `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/past-drafts${mineQuery("sleeper", username)}`;
  return request<LoadedPastDrafts>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, SLEEPER_404);
      const body = await answer.json();
      return looksLikePastDrafts(body)
        ? { kind: "ok", past: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
