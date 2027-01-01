/** Fetching the season (`GET /api/v1/nfl/schedule`). No browser globals here. */
import type { NflScheduleOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { has } from "../core/has";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";

export type LoadedSchedule =
  | { readonly kind: "ok"; readonly schedule: NflScheduleOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

function looksLikeSchedule(body: unknown): body is NflScheduleOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.season === "number" && Array.isArray(value.clubs);
}

/** Whether a kept answer has every field the page draws, so one an older version kept can't
 * break it. */
export function wholeSchedule(body: unknown): body is NflScheduleOut {
  return (
    looksLikeSchedule(body) &&
    has(body, ["week"]) &&
    body.clubs.every(
      (club) =>
        has(club, ["team", "weeks"]) &&
        Array.isArray(club.weeks) &&
        club.weeks.every((game) => game === null || has(game, ["opponent", "home", "neutral"])),
    )
  );
}

/** Never throws; gives up after `timeoutMs`. */
export async function loadSchedule(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedSchedule> {
  const got = await request<LoadedSchedule>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/nfl/schedule",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "There is no schedule.");
      const body = await answer.json();
      return looksLikeSchedule(body)
        ? { kind: "ok", schedule: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}
