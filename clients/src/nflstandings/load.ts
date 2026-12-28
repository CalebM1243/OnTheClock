/** Fetching the standings (`GET /api/v1/nfl/standings`). No browser globals here. */
import type { NflStandingsOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";

export type LoadedStandings =
  | { readonly kind: "ok"; readonly standings: NflStandingsOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

function looksLikeStandings(body: unknown): body is NflStandingsOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.season === "number" && Array.isArray(value.clubs);
}

/** Never throws; gives up after `timeoutMs`. */
export async function loadStandings(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedStandings> {
  const got = await request<LoadedStandings>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/nfl/standings",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "There are no standings.");
      const body = await answer.json();
      return looksLikeStandings(body)
        ? { kind: "ok", standings: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}
