/** `GET /api/v1/playoff-pool?scoring=` and what its answers mean. */
import type { PlayoffPoolOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, errorText, NEEDS_HTTPS } from "../core/words";

export type PoolFetch = (
  url: string,
  init: { headers: Record<string, string>; signal: AbortSignal },
) => Promise<{ status: number; json(): Promise<unknown> }>;

export const SCORINGS = [
  ["ppr", "Full PPR"],
  ["half", "Half PPR"],
  ["std", "Standard"],
] as const;
export type Scoring = (typeof SCORINGS)[number][0];

/** The first answer of a day reads the whole season. */
export const POOL_TIMEOUT_MS = 40_000;

export type LoadedPool =
  | { readonly kind: "ok"; readonly pool: PlayoffPoolOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export function looksLikePool(value: unknown): value is PlayoffPoolOut {
  if (typeof value !== "object" || value === null) return false;
  const pool = value as Record<string, unknown>;
  return (
    typeof pool.status === "string" && Array.isArray(pool.clubs) && Array.isArray(pool.players)
  );
}

/** Never throws. */
export async function loadPool(
  fetchFn: PoolFetch,
  baseUrl: string,
  token: string,
  scoring: Scoring,
): Promise<LoadedPool> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/playoff-pool?scoring=${scoring}`,
    {},
    POOL_TIMEOUT_MS,
    async (answer, { secure }): Promise<LoadedPool> => {
      if (answer.status === 401) {
        if (!secure) return { kind: "problem", message: NEEDS_HTTPS };
        return { kind: "needs-key", wrongKey: token !== "" };
      }
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const body = await answer.json();
      return looksLikePool(body)
        ? { kind: "ok", pool: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}
