/** `GET /api/v1/puzzle` and what each answer means for the page. No browser globals here:
 * the page passes its own `fetch`. */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { Puzzle } from "../core/api.gen";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";
import type { LeagueFetch } from "../league/load";

export type Read =
  | { readonly kind: "ok"; readonly puzzle: Puzzle }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 30_000;

const isPuzzle = (body: unknown): body is Puzzle =>
  Array.isArray((body as Partial<Puzzle> | null)?.players);

/** Today's puzzle, or the one of `day`. Never throws; gives up after a timeout. */
export async function loadPuzzle(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  day: number | null,
): Promise<Read> {
  const path = day === null ? "/api/v1/puzzle" : `/api/v1/puzzle?day=${day}`;
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Read> => {
      if (answer.status === 401 || answer.status === 403) {
        return secure
          ? { kind: "needs-key", wrongKey: sent !== "" }
          : { kind: "problem", message: NEEDS_HTTPS };
      }
      if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const body: unknown = await answer.json().catch(() => null);
      return isPuzzle(body)
        ? { kind: "ok", puzzle: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? { kind: "problem", message: noAnswerProblem(got).message } : got;
}
