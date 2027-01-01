/** Reading and changing your picks (`/api/v1/picks`). The page passes its own `fetch`. */
import type { PicksIn, PicksOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { readableDetail } from "../site/problem-words";

export type PicksFetch = (
  url: string,
  init: {
    headers: Record<string, string>;
    signal?: AbortSignal;
    credentials?: "same-origin";
    method?: "PUT";
    body?: string;
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export type Loaded =
  | { readonly kind: "ok"; readonly picks: PicksOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

const TIMEOUT_MS = 20_000;

async function detailOf(answer: { json(): Promise<unknown> }): Promise<unknown> {
  try {
    return ((await answer.json()) as { detail?: unknown } | null)?.detail;
  } catch {
    return null;
  }
}

function looksLikePicks(body: unknown): body is PicksOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.games) && Array.isArray(value.weeks);
}

async function call(
  fetchFn: PicksFetch,
  baseUrl: string,
  token: string,
  path: string,
  change: PicksIn | null,
): Promise<Loaded> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    change === null ? {} : { method: "PUT" as const, body: JSON.stringify(change) },
    TIMEOUT_MS,
    async (answer, { secure }): Promise<Loaded> => {
      if (answer.status === 401) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: token !== "" };
      }
      if (answer.status !== 200) {
        const words = readableDetail(answer.status, await detailOf(answer));
        return { kind: "problem", message: words ?? errorText(answer.status) };
      }
      const value = await answer.json();
      return looksLikePicks(value)
        ? { kind: "ok", picks: value }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

export interface Week {
  readonly season: number;
  readonly week: number;
}

/** A week (`null`: the one being played). */
export function loadPicks(
  fetchFn: PicksFetch,
  baseUrl: string,
  token: string,
  week: Week | null,
): Promise<Loaded> {
  const path = week === null ? "/api/v1/picks" : `/api/v1/picks/${week.season}/${week.week}`;
  return call(fetchFn, baseUrl, token, path, null);
}

export function changePicks(
  fetchFn: PicksFetch,
  baseUrl: string,
  token: string,
  week: Week,
  change: PicksIn,
): Promise<Loaded> {
  return call(fetchFn, baseUrl, token, `/api/v1/picks/${week.season}/${week.week}`, change);
}
