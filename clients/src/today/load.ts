/** Fetching the news (`GET /api/v1/today`). No browser globals here. */
import type { TodayOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";

export const DAYS = 7;

export type LoadedNews =
  | { readonly kind: "ok"; readonly news: TodayOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

const looksLikeNews = (body: unknown): body is TodayOut =>
  typeof body === "object" && body !== null && Array.isArray((body as { rows?: unknown }).rows);

/** Never throws; gives up after `timeoutMs`. */
export async function loadNews(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedNews> {
  const got = await request<LoadedNews>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/today?days=${DAYS}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "There is no such page.");
      const body = await answer.json();
      return looksLikeNews(body)
        ? { kind: "ok", news: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}
