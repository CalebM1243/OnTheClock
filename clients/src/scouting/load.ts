/**
 * Fetching a league's scouting report (`GET /api/v1/{sleeper|espn|yahoo}/leagues/{league}/scouting`)
 * and what each answer means for the page. A Sleeper or Yahoo report is made on request; an ESPN
 * one is the report the server kept from the extension's last read of the league page.
 * No browser globals here: the page passes its own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { siteDown } from "../site/problem-words";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY } from "../core/words";
import type { ScoutingReport } from "../core/api.gen";
import {
  CONNECT_YAHOO,
  connectYahoo,
  YAHOO_404,
  YAHOO_DOWN,
  type LeagueFetch,
  type Platform,
} from "../league/load";

export type { Platform };

export type Scouted =
  | { readonly kind: "ok"; readonly report: ScoutingReport }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  /** `notYet`: nothing is wrong, there is just no report to show so far. */
  | { readonly kind: "problem"; readonly message: string; readonly notYet?: true };

/** Reading three past seasons and simulating rounds 1-2 can take a while the first time. */
export const SCOUT_TIMEOUT_MS = 60_000;

const NOT_FOUND: Record<Platform, string> = {
  sleeper: "That Sleeper league wasn't found. Check the link or number.",
  espn:
    "We haven't read this league's past drafts yet. Open the league on ESPN with the " +
    "extension on, then look again.",
  yahoo: YAHOO_404,
};
const EXPIRED =
  "We need a fresh look at this league's past drafts. Open the league on ESPN with the " +
  "extension on, then look again.";
const UNAVAILABLE: Record<Platform, string> = {
  sleeper: "Sleeper isn't answering, or something went wrong on our side. Try again soon.",
  espn: "Something went wrong on our side. Try again soon.",
  yahoo: YAHOO_DOWN,
};
const UNEXPECTED = BAD_ANSWER;

/** A failed read: the site the server names, else what is usual for the platform. */
async function unavailable(
  answer: { readonly status: number; json: () => Promise<unknown> },
  platform: Platform,
): Promise<Scouted> {
  const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
  const said = siteDown(answer.status, body?.detail);
  return { kind: "problem", message: said ?? UNAVAILABLE[platform] };
}

/** A league's scouting report. Never throws; gives up after `timeoutMs`. */
export async function loadScouting(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  leagueId: string,
  timeoutMs = SCOUT_TIMEOUT_MS,
  platform: Platform = "sleeper",
): Promise<Scouted> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/scouting`;
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    timeoutMs,
    async (answer, { secure }): Promise<Scouted> => {
      if (answer.status === 401) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: token !== "" };
      }
      if (answer.status === CONNECT_YAHOO && platform === "yahoo")
        return connectYahoo(await answer.json().catch(() => null));
      if (answer.status === 404) {
        const notYet = platform === "espn" ? { notYet: true as const } : {};
        return { kind: "problem", message: NOT_FOUND[platform], ...notYet };
      }
      if (answer.status === 410 && platform === "espn")
        return { kind: "problem", message: EXPIRED };
      if (answer.status === 429) {
        return { kind: "problem", message: TOO_MANY };
      }
      if (answer.status !== 200) return unavailable(answer, platform);
      const body = await answer.json();
      return looksLikeReport(body)
        ? { kind: "ok", report: body }
        : { kind: "problem", message: UNEXPECTED };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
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
