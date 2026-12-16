/**
 * Fetching the strategies page's data (`GET /api/v1/strategies`). The same rules as
 * the stats page (key only over https, a timeout, never throws): see `stats/load.ts`.
 */
import type { Strategies } from "../core/api.gen";
import { loadShowcase, type Loaded, type StatsFetch } from "../stats/load";

export const STRATEGIES_PATH = "/api/v1/strategies";

export function loadStrategies(
  fetchFn: StatsFetch,
  baseUrl: string,
  token: string,
  timeoutMs?: number,
): Promise<Loaded<Strategies>> {
  return loadShowcase(fetchFn, baseUrl, token, STRATEGIES_PATH, looksLikeStrategies, timeoutMs);
}

/** Enough of a check that the page can draw: a list of strategies, each with a name,
 * a verdict and its results lists. */
export function looksLikeStrategies(body: unknown): body is Strategies {
  if (typeof body !== "object" || body === null) return false;
  const list = (body as { strategies?: unknown }).strategies;
  return (
    Array.isArray(list) &&
    list.length > 0 &&
    list.every((item: unknown) => {
      if (typeof item !== "object" || item === null) return false;
      const s = item as Record<string, unknown>;
      return (
        typeof s.name === "string" &&
        typeof s.verdict === "string" &&
        Array.isArray(s.results) &&
        Array.isArray(s.withOdds)
      );
    })
  );
}
