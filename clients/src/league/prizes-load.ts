/** Reading and saving a league's prizes (issue #2207). */
import type { PrizeSetup, PrizesOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedPrizes = { readonly kind: "ok"; readonly prizes: PrizesOut } | Failure;

const ESPN_404 =
  "Nothing from ESPN yet. The extension sends your league after it reads it on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

const NOT_SAVED = "Not saved. Try again.";

function looksLikePrizes(body: unknown): body is PrizesOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.teams) && Array.isArray(value.rows);
}

function pathOf(platform: Platform, leagueId: string): string {
  return `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/prizes`;
}

/** The setup and who has won what. Never throws. */
export function loadPrizes(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
): Promise<LoadedPrizes> {
  return request<LoadedPrizes>(
    fetchFn,
    baseUrl,
    token,
    pathOf(platform, leagueId),
    async (answer, sent) => {
      if (answer.status !== 200)
        return failure(answer.status, sent, platform === "sleeper" ? SLEEPER_404 : ESPN_404);
      const body = await answer.json();
      return looksLikePrizes(body)
        ? { kind: "ok", prizes: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}

export type Saved =
  { readonly ok: true; readonly prizes: PrizesOut } | { readonly ok: false; message: string };

/** Keep the setup on the server: the answer is the page as it now reads. Never throws. */
export async function savePrizes(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  setup: PrizeSetup,
): Promise<Saved> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    pathOf(platform, leagueId),
    { method: "PUT", body: JSON.stringify(setup) },
    LOAD_TIMEOUT_MS,
    async (answer): Promise<Saved> => {
      if (answer.status !== 200) return { ok: false, message: NOT_SAVED };
      const body = await answer.json();
      return looksLikePrizes(body) ? { ok: true, prizes: body } : { ok: false, message: NOT_SAVED };
    },
  );
  return unanswered(got) ? { ok: false, message: noAnswerProblem(got).message } : got;
}
