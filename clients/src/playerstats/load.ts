/**
 * The stats page's read (`GET /api/v1/stats/players`). No browser globals: the page passes
 * its own `fetch`. Never throws, and gives up after a timeout.
 */
import type { PlayerStatsOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type { LeagueFetch } from "../league/load";
import { readableDetail } from "../site/problem-words";

export type Position = "all" | "QB" | "RB" | "WR" | "TE" | "FLEX";
export type Per = "total" | "game";
export type Scoring = "ppr" | "half" | "std";

/** What the server is asked for; sorting and filtering are the page's own. */
export interface Question {
  /** `null`: the newest. */
  readonly season: number | null;
  readonly from: number | null;
  readonly to: number | null;
  readonly position: Position;
  readonly per: Per;
  readonly scoring: Scoring;
  readonly tePremium: "0" | "0.5" | "1";
  /** The "More" numbers too. */
  readonly more?: boolean;
}

export type Loaded =
  | { readonly kind: "ok"; readonly stats: PlayerStatsOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 30_000;

export function statsPath(question: Question): string {
  const { season, from, to, position, per, scoring, tePremium } = question;
  const asked = new URLSearchParams({ position, per, scoring, te_premium: tePremium });
  if (season !== null) asked.set("season", String(season));
  if (from !== null) asked.set("from", String(from));
  if (to !== null) asked.set("to", String(to));
  if (question.more === true) asked.set("more", "1");
  return `/api/v1/stats/players?${asked.toString()}`;
}

function isStats(body: unknown): body is PlayerStatsOut {
  return Array.isArray((body as Partial<PlayerStatsOut> | null)?.players);
}

async function read(
  answer: { status: number; json(): Promise<unknown> },
  sent: string,
): Promise<Loaded> {
  if (answer.status === 401) return { kind: "needs-key", wrongKey: sent !== "" };
  if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
  const body: unknown = await answer.json().catch(() => null);
  if (answer.status !== 200) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const message = readableDetail(answer.status, detail) ?? errorText(answer.status);
    return { kind: "problem", message };
  }
  return isStats(body) ? { kind: "ok", stats: body } : { kind: "problem", message: BAD_ANSWER };
}

export async function loadStats(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  question: Question,
): Promise<Loaded> {
  const got = await ask(
    fetch,
    serverUrl,
    token,
    statsPath(question),
    {},
    TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded> => {
      const loaded = await read(answer, sent);
      return loaded.kind === "needs-key" && !secure
        ? { kind: "problem", message: NEEDS_HTTPS }
        : loaded;
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}
