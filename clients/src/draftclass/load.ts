/** Reading `GET /api/v1/draft-class`: needs no key, never throws. With one (or a signed-in
 * cookie) the answer also names teammates. */
import type { DraftClass } from "../core/api.gen";
import { keyHeaders } from "../core/ask";

export const CLASS_PATH = "/api/v1/draft-class";

export type ClassFetch = (url: string, init?: RequestInit) => Promise<Response>;

export type Loaded = { readonly data: DraftClass } | { readonly failed: string };

export async function loadClass(
  fetchFn: ClassFetch,
  baseUrl: string,
  year: number | null,
  token = "",
  timeoutMs = 10_000,
): Promise<Loaded> {
  const asked = year === null ? "" : `?year=${year}`;
  try {
    const answer = await fetchFn(`${baseUrl}${CLASS_PATH}${asked}`, {
      headers: keyHeaders(baseUrl, token),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!answer.ok) return { failed: `Something went wrong on our side. (${answer.status})` };
    const body = (await answer.json()) as Partial<DraftClass>;
    if (!Array.isArray(body.players) || !Array.isArray(body.years))
      return { failed: "Something went wrong on our side. (200)" };
    return { data: body as DraftClass };
  } catch {
    return { failed: "Check your internet connection, then try again." };
  }
}
