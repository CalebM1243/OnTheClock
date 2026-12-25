/** Reading `GET /api/v1/handcuffs`: needs no key, never throws. */
import type { Handcuffs } from "../core/api.gen";

export const HANDCUFFS_PATH = "/api/v1/handcuffs";

export type ListFetch = (url: string, init?: RequestInit) => Promise<Response>;

export function looksLikeList(body: unknown): body is Handcuffs {
  if (typeof body !== "object" || body === null) return false;
  const { line, teams } = body as { line?: unknown; teams?: unknown };
  return (
    (line === null || typeof line === "string") &&
    Array.isArray(teams) &&
    teams.every(
      (t: unknown) =>
        typeof t === "object" &&
        t !== null &&
        ["team", "name", "logo", "starter", "backup"].every(
          (key) => typeof (t as Record<string, unknown>)[key] === "string",
        ),
    )
  );
}

export async function loadList(
  fetchFn: ListFetch,
  baseUrl: string,
  timeoutMs = 10_000,
): Promise<Handcuffs | null> {
  try {
    const answer = await fetchFn(baseUrl + HANDCUFFS_PATH, {
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!answer.ok) return null;
    const body: unknown = await answer.json();
    return looksLikeList(body) ? body : null;
  } catch {
    return null;
  }
}
