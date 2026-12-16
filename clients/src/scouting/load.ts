/**
 * Fetching a Sleeper league's scouting report
 * (`GET /api/v1/sleeper/leagues/{league}/scouting`) and what each answer means for the
 * page. No browser globals here: the page passes its own `fetch`.
 */
import type { ScoutingReport } from "../core/api.gen";
import { checkServerUrl } from "../core/server-url";
import type { LeagueFetch } from "../league/load";
import { NEEDS_HTTPS } from "../stats/load";

export type Scouted =
  | { readonly kind: "ok"; readonly report: ScoutingReport }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

/** Reading three past seasons and simulating rounds 1-2 can take a while the first time. */
export const SCOUT_TIMEOUT_MS = 60_000;

const NOT_FOUND = "That Sleeper league wasn't found. Check the link or number.";
const UNEXPECTED = "The server sent something this page doesn't understand. Reload the page.";

/** A league's scouting report. Never throws; gives up after `timeoutMs`. */
export async function loadScouting(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = SCOUT_TIMEOUT_MS,
): Promise<Scouted> {
  const secure = checkServerUrl(baseUrl).ok;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token !== "" && secure) headers.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const path = `/api/v1/sleeper/leagues/${encodeURIComponent(leagueId)}/scouting`;
    const answer = await fetchFn(`${baseUrl}${path}`, {
      headers,
      signal: controller.signal,
      credentials: "same-origin",
    });
    if (answer.status === 401) {
      if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
      return { kind: "needs-key", wrongKey: token !== "" };
    }
    if (answer.status === 404) return { kind: "problem", message: NOT_FOUND };
    if (answer.status === 429) {
      return { kind: "problem", message: "Too many requests. Wait a minute and try again." };
    }
    if (answer.status !== 200) {
      return { kind: "problem", message: "Sleeper or the server is unavailable. Try again soon." };
    }
    const body = await answer.json();
    return looksLikeReport(body)
      ? { kind: "ok", report: body }
      : { kind: "problem", message: UNEXPECTED };
  } catch {
    return { kind: "problem", message: "Couldn't reach the server. Try again in a moment." };
  } finally {
    clearTimeout(timer);
  }
}

export function looksLikeReport(body: unknown): body is ScoutingReport {
  if (typeof body !== "object" || body === null) return false;
  const report = body as Partial<ScoutingReport>;
  return (
    Array.isArray(report.leaguemates) &&
    Array.isArray(report.notes) &&
    Array.isArray(report.seasonsRead) &&
    typeof report.earlyRounds === "number"
  );
}

/** "38%" for a share; "<1%" below one percent. */
export function shareText(share: number): string {
  if (share > 0 && share < 0.005) return "<1%";
  return `${Math.round(share * 100)}%`;
}
