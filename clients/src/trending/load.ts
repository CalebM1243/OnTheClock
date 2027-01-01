/** Reading `GET /api/v1/trending` and which of those players nobody has in your leagues.
 * Never throws. */
import type { TrendingLeague, TrendingOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "../league/load";

/** The most leagues asked about at once, of each site (the server takes no more). */
export const MAX_ASKED = 10;

export interface Server {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

export type LoadedTrending = { readonly kind: "ok"; readonly lists: TrendingOut } | Failure;

const looksLikeLists = (body: unknown): body is TrendingOut => {
  const lists = body as Partial<TrendingOut> | null;
  return Array.isArray(lists?.added) && Array.isArray(lists.dropped);
};

const NOT_READ = "We couldn't read today's adds and drops.";

export async function loadTrending(at: Server): Promise<LoadedTrending> {
  return request<LoadedTrending>(
    at.fetch,
    at.serverUrl,
    at.token,
    "/api/v1/trending",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_READ);
      const body: unknown = await answer.json().catch(() => null);
      return looksLikeLists(body)
        ? { kind: "ok", lists: body }
        : { kind: "problem", message: NOT_READ };
    },
    LOAD_TIMEOUT_MS,
  );
}

export interface Asked {
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
}

/** Which players are free in each league; `[]` when it can't be told now. */
export async function loadFree(
  at: Server,
  leagues: readonly Asked[],
): Promise<readonly TrendingLeague[]> {
  if (leagues.length === 0) return [];
  const query = leagues
    .map((one) => `${one.platform}=${encodeURIComponent(one.leagueId)}`)
    .join("&");
  const got = await request<{ kind: "ok"; leagues: readonly TrendingLeague[] } | Failure>(
    at.fetch,
    at.serverUrl,
    at.token,
    `/api/v1/trending/leagues?${query}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_READ);
      const body = (await answer.json().catch(() => null)) as {
        leagues?: readonly TrendingLeague[];
      } | null;
      return Array.isArray(body?.leagues)
        ? { kind: "ok", leagues: body.leagues }
        : { kind: "problem", message: NOT_READ };
    },
    LOAD_TIMEOUT_MS,
  );
  return got.kind === "ok" ? got.leagues : [];
}
