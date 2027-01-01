/** Reading `GET /api/v1/milestones`: needs no key, never throws. */
import { keyHeaders } from "../core/ask";
import type { Milestones } from "../core/api.gen";

export const MILESTONES_PATH = "/api/v1/milestones";

export type ListFetch = (url: string, init?: RequestInit) => Promise<Response>;

export function looksLikeMilestones(body: unknown): body is Milestones {
  if (typeof body !== "object" || body === null) return false;
  const { week, marks, birthdays, former } = body as Record<string, unknown>;
  return (
    (week === null || typeof week === "number") &&
    [marks, birthdays, former].every(
      (list) =>
        Array.isArray(list) &&
        list.every(
          (item: unknown) =>
            typeof (item as { player?: { name?: unknown } } | null)?.player?.name === "string",
        ),
    )
  );
}

export async function loadMilestones(
  fetchFn: ListFetch,
  baseUrl: string,
  // The server's first answer after a restart reads the whole season.
  timeoutMs = 30_000,
  /** Goes along so that the answer asked for early, with the key, is this one. */
  token = "",
): Promise<Milestones | null> {
  try {
    const answer = await fetchFn(baseUrl + MILESTONES_PATH, {
      headers: keyHeaders(baseUrl, token),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!answer.ok) return null;
    const body: unknown = await answer.json();
    return looksLikeMilestones(body) ? body : null;
  } catch {
    return null;
  }
}
