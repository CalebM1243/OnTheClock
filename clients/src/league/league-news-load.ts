/** Fetching `GET /api/v1/league-news` (#3046). No browser globals here. */
import type { LeagueNewsOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "./load";

export type LoadedLeagueNews = { readonly kind: "ok"; readonly news: LeagueNewsOut } | Failure;

export interface NewsAsk {
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  readonly username: string;
  /** How many weeks back, 0 for this week. */
  readonly week: number;
}

const looks = (body: unknown): body is LeagueNewsOut =>
  typeof body === "object" && body !== null && Array.isArray((body as { rows?: unknown }).rows);

export function loadLeagueNews(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  asked: NewsAsk,
): Promise<LoadedLeagueNews> {
  const query = new URLSearchParams({
    platform: asked.platform,
    league: asked.leagueId,
    week: String(asked.week),
    ...(asked.username === "" ? {} : { user: asked.username }),
  });
  return request<LoadedLeagueNews>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/league-news?${query.toString()}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "That league wasn't found.");
      const body = await answer.json();
      return looks(body) ? { kind: "ok", news: body } : { kind: "problem", message: BAD_ANSWER };
    },
    LOAD_TIMEOUT_MS,
  );
}
