/**
 * The rankings page's read (`GET /api/v1/rankings`). No browser globals: the page passes
 * its own `fetch`. Never throws, and gives up after a timeout.
 */
import type { Rankings } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, TOO_MANY, errorText } from "../core/words";
import type { LeagueFetch } from "../league/load";
import { readableDetail } from "../site/problem-words";

/** `four`: the best at QB, RB, WR and TE, side by side on a wide screen. */
export type Position = "QB" | "RB" | "WR" | "TE" | "FLEX" | "K" | "DEF" | "four";
export type Span = "week" | "rest";
export type Scoring = "ppr" | "half" | "std";

export interface Choice {
  readonly position: Position;
  readonly span: Span;
  readonly scoring: Scoring;
  readonly tePremium: "0" | "0.5" | "1";
}

export type Loaded =
  | { readonly kind: "ok"; readonly rankings: Rankings }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 20_000;

export function rankingsPath(choice: Choice): string {
  const { position, span, scoring, tePremium } = choice;
  return `/api/v1/rankings?scoring=${scoring}&te_premium=${tePremium}&position=${position}&span=${span}`;
}

function isRankings(body: unknown): body is Rankings {
  return Array.isArray((body as Partial<Rankings> | null)?.players);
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
  return isRankings(body)
    ? { kind: "ok", rankings: body }
    : { kind: "problem", message: BAD_ANSWER };
}

export async function loadRankings(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  choice: Choice,
): Promise<Loaded> {
  const got = await ask(
    fetch,
    serverUrl,
    token,
    rankingsPath(choice),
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
