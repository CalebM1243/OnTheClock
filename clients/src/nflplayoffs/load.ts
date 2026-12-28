/** `GET /api/v1/nfl/playoffs` and `/playoffs/mine`, and what their answers mean. */
import type { NflPlayoffsOut, PlayoffMyPlayersOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, errorText, NEEDS_HTTPS } from "../core/words";

export type BracketFetch = (
  url: string,
  init: { headers: Record<string, string>; signal: AbortSignal },
) => Promise<{ status: number; json(): Promise<unknown> }>;

/** The first answer reads four rounds of games and their players. */
export const BRACKET_TIMEOUT_MS = 30_000;

export type LoadedBracket =
  | { readonly kind: "ok"; readonly playoffs: NflPlayoffsOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export function looksLikePlayoffs(value: unknown): value is NflPlayoffsOut {
  if (typeof value !== "object" || value === null) return false;
  const read = value as Record<string, unknown>;
  return typeof read.status === "string" && Array.isArray(read.rounds);
}

/** Never throws. */
export async function loadBracket(
  fetchFn: BracketFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedBracket> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/nfl/playoffs",
    {},
    BRACKET_TIMEOUT_MS,
    async (answer, { secure }): Promise<LoadedBracket> => {
      if (answer.status === 401) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: token !== "" };
      }
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const body = await answer.json();
      return looksLikePlayoffs(body)
        ? { kind: "ok", playoffs: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** The person's own players; `null` when they can't be read (the bracket stands alone). */
export async function loadMine(
  fetchFn: BracketFetch,
  baseUrl: string,
  token: string,
  username: string | null,
): Promise<PlayoffMyPlayersOut | null> {
  const asked = username === null ? "" : `?username=${encodeURIComponent(username)}`;
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/nfl/playoffs/mine${asked}`,
    {},
    BRACKET_TIMEOUT_MS,
    async (answer): Promise<PlayoffMyPlayersOut | null> => {
      if (answer.status !== 200) return null;
      const body = (await answer.json()) as Partial<PlayoffMyPlayersOut> | null;
      return body !== null && Array.isArray(body.players) ? (body as PlayoffMyPlayersOut) : null;
    },
  );
  return unanswered(got) ? null : got;
}
