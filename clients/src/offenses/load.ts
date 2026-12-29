/** How each offense plays (`GET /api/v1/offenses`). No league in it. */
import type { OffensesOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type Failure } from "../league/load";
import type { LeagueFetch } from "../league/load";

export const OFFENSES_PATH = "/api/v1/offenses";

export type LoadedOffenses = { readonly kind: "ok"; readonly found: OffensesOut } | Failure;

const NOT_THERE = "We couldn't find this season's plays. Try again in a few minutes.";

/** Never throws. */
export function loadOffenses(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedOffenses> {
  return request<LoadedOffenses>(
    fetchFn,
    baseUrl,
    token,
    OFFENSES_PATH,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as OffensesOut | null;
      return Array.isArray(body?.teams)
        ? { kind: "ok", found: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
