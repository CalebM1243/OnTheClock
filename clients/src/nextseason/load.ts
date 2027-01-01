/**
 * The early picks page's one call (`GET /api/v1/early-picks`), and which league's players to
 * mark: only a league this browser knows keeps players. No browser globals here.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { EarlyPicksOut } from "../core/api.gen";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import { loadChoice } from "../league/choice";
import { keepsPlayers } from "../site/league-kind";

export type EarlyFetch = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal; credentials?: "same-origin" },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Scoring = "ppr" | "half" | "std";

export interface Asked {
  readonly scoring: Scoring;
  readonly superflex: boolean;
}

export interface Kept {
  readonly leagueId: string;
  readonly username: string;
}

export type Loaded =
  | { readonly kind: "ok"; readonly picks: EarlyPicksOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const EARLY_PATH = "/api/v1/early-picks";
export const TIMEOUT_MS = 30_000;

/** The chosen league, when it is one that keeps players (keeper or dynasty). */
export function keptLeague(store: { getItem(key: string): string | null }): Kept | null {
  const choice = loadChoice(store);
  return choice !== null && keepsPlayers(store, choice.leagueId)
    ? { leagueId: choice.leagueId, username: choice.username }
    : null;
}

export function path(asked: Asked, kept: Kept | null): string {
  const query = new URLSearchParams({
    scoring: asked.scoring,
    superflex: String(asked.superflex),
  });
  if (kept !== null) {
    query.set("league", kept.leagueId);
    query.set("user", kept.username);
  }
  return `${EARLY_PATH}?${query.toString()}`;
}

function failure(status: number, token: string): Loaded {
  if (status === 401) return { kind: "needs-key", wrongKey: token !== "" };
  if (status === 429) return { kind: "problem", message: TOO_MANY };
  if (status === 409 || status === 503) {
    return {
      kind: "problem",
      message: "Next season's list can't be read right now. Try again in a minute.",
    };
  }
  return { kind: "problem", message: errorText(status) };
}

export function looksLikePicks(body: unknown): body is EarlyPicksOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return (
    Array.isArray(value.players) &&
    Array.isArray(value.risers) &&
    Array.isArray(value.fallers) &&
    Array.isArray(value.yours) &&
    typeof value.season === "string"
  );
}

/** Next season's early picks. Never throws; gives up after `timeoutMs`. */
export async function loadEarly(
  fetchFn: EarlyFetch,
  baseUrl: string,
  token: string,
  asked: Asked,
  kept: Kept | null,
  timeoutMs = TIMEOUT_MS,
): Promise<Loaded> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path(asked, kept),
    { method: "GET" },
    timeoutMs,
    async (answer, { secure, sent }): Promise<Loaded> => {
      if (answer.status === 200) {
        const body = await answer.json();
        return looksLikePicks(body)
          ? { kind: "ok", picks: body }
          : { kind: "problem", message: BAD_ANSWER };
      }
      const failed = failure(answer.status, sent);
      return failed.kind === "needs-key" && !secure
        ? { kind: "problem", message: NEEDS_HTTPS }
        : failed;
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}
