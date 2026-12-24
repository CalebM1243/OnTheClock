/**
 * The draft-vs-reality report (`GET /api/v1/{platform}/leagues/{league}/draft-report`):
 * the server grades the league's finished draft against what its players really scored.
 * Never throws.
 */
import type { SeasonDraftReport } from "../core/api.gen";
import { startsOnceOf } from "./season-over";
import {
  ESPN_HISTORY_404,
  failure,
  LOAD_TIMEOUT_MS,
  mineQuery,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type LeagueFetch,
  type Loaded,
  type Platform,
} from "./load";

export type LoadedDraft =
  { readonly kind: "ok"; readonly report: SeasonDraftReport } | Exclude<Loaded, { kind: "ok" }>;

export const NO_DRAFT =
  "This league has no finished draft to grade (or the draft isn't on the platform's record).";

export function loadDraftReport(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
  username?: string,
): Promise<LoadedDraft> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/draft-report${mineQuery(platform, username)}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedDraft>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const starts = await startsOnceOf(answer);
        if (starts !== null) return { kind: "stale", message: starts, waiting: true };
        return { kind: "problem", message: NO_DRAFT };
      }
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikeDraft(body)
        ? { kind: "ok", report: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export function looksLikeDraft(body: unknown): body is SeasonDraftReport {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.picks) &&
    Array.isArray(value.teamDrafts) &&
    Array.isArray(value.curve) &&
    typeof value.teams === "number"
  );
}
