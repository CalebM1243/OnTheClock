/** Who is playing more or less (`GET /api/v1/nfl/roles`). No league in it. Read-only. */
import type { NflRolesOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type Failure } from "../league/load";
import type { LeagueFetch } from "../league/load";

export const ROLES_PATH = "/api/v1/nfl/roles";

export type LoadedRoles = { readonly kind: "ok"; readonly roles: NflRolesOut } | Failure;

const NOT_THERE = "We couldn't find this season's games. Try again in a few minutes.";

/** Never throws. */
export function loadRoles(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<LoadedRoles> {
  return request<LoadedRoles>(
    fetchFn,
    baseUrl,
    token,
    ROLES_PATH,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as NflRolesOut | null;
      return Array.isArray(body?.rows) && Array.isArray(body.newTeam)
        ? { kind: "ok", roles: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
