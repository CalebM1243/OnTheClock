/** `GET /api/v1/injuries`: the week's injury report by game. No league in it. */
import type { Injuries } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
} from "../league/load";

export type LoadedInjuries = { readonly kind: "ok"; readonly report: Injuries } | Failure;

const NOT_THERE = "We couldn't find the practice report. Try again in a few minutes.";

/** Never throws. */
export function loadInjuries(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedInjuries> {
  return request<LoadedInjuries>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/injuries",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as Injuries | null;
      return Array.isArray(body?.games)
        ? { kind: "ok", report: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
