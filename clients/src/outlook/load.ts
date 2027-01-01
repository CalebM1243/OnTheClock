/** `GET /api/v1/nfl/outlook`: the week's weather and expected points. No league in it. */
import type { OutlookOut } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
} from "../league/load";

export type LoadedOutlook = { readonly kind: "ok"; readonly outlook: OutlookOut } | Failure;

const NOT_THERE = "We couldn't find this week's games. Try again in a few minutes.";

/** Never throws. */
export function loadOutlook(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedOutlook> {
  return request<LoadedOutlook>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/nfl/outlook",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as OutlookOut | null;
      return Array.isArray(body?.games)
        ? { kind: "ok", outlook: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
