/** Who gets the ball close to the goal line (`GET /api/v1/near-goal`). No league in it. */
import type { NearGoalOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type Failure } from "../league/load";
import type { LeagueFetch } from "../league/load";

export const NEAR_GOAL_PATH = "/api/v1/near-goal";

export type Weeks = "season" | "4" | "1";

export type LoadedNearGoal = { readonly kind: "ok"; readonly found: NearGoalOut } | Failure;

const NOT_THERE = "We couldn't find this season's plays. Try again in a few minutes.";

/** Never throws. */
export function loadNearGoal(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  weeks: Weeks,
): Promise<LoadedNearGoal> {
  return request<LoadedNearGoal>(
    fetchFn,
    baseUrl,
    token,
    `${NEAR_GOAL_PATH}?weeks=${weeks}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as NearGoalOut | null;
      return Array.isArray(body?.rows)
        ? { kind: "ok", found: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
