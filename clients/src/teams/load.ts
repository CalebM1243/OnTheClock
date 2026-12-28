/** Fetching one club (`GET /api/v1/nfl/teams/{team}`). No browser globals here. */
import type { NflTeamOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";

export type LoadedTeam =
  | { readonly kind: "ok"; readonly team: NflTeamOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

function looksLikeTeam(body: unknown): body is NflTeamOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.team === "string" && Array.isArray(value.positions);
}

/** Never throws; gives up after `timeoutMs`. */
export async function loadTeam(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  code: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedTeam> {
  const got = await request<LoadedTeam>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/nfl/teams/${encodeURIComponent(code)}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "There is no such team.");
      const body = await answer.json();
      return looksLikeTeam(body)
        ? { kind: "ok", team: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}
