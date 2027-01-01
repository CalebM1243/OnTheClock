/** `GET /api/v1/season-values`: bounded by a timeout, never throws. */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { SeasonValuesOut } from "../core/api.gen";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";
import type { BoardFetch, Result } from "../board/load";

export const LOAD_TIMEOUT_MS = 60_000;

export type Scoring = "ppr" | "half" | "std";

function looksRight(body: unknown): body is SeasonValuesOut {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  return Array.isArray(v.players) && typeof v.season === "string" && typeof v.weeks === "number";
}

function failure(status: number, token: string): Result<never> {
  if (status === 401) return { kind: "needs-key", wrongKey: token !== "" };
  if (status === 429) return { kind: "problem", message: TOO_MANY };
  return { kind: "problem", message: errorText(status) };
}

export async function loadSeasonValues(
  fetchFn: BoardFetch,
  baseUrl: string,
  token: string,
  scoring: Scoring,
  teams: number,
): Promise<Result<SeasonValuesOut>> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/season-values?scoring=${scoring}&teams=${teams}`,
    { method: "GET" },
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Result<SeasonValuesOut>> => {
      if (answer.status === 401 && !secure) return { kind: "problem", message: NEEDS_HTTPS };
      if (answer.status !== 200) return failure(answer.status, sent);
      const body = await answer.json();
      return looksRight(body)
        ? { kind: "ok", value: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}
