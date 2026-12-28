/** Reading a shared week recap (`GET /api/v1/recaps/{id}`): needs no key, never throws. */
import type { SharedRecap } from "../core/api.gen";

export type RecapFetch = (url: string, init: RequestInit) => Promise<Response>;

export type LoadedRecap =
  | { readonly kind: "ok"; readonly recap: SharedRecap }
  /** Wrong, ended, taken back or switched off: the page says the same for each. */
  | { readonly kind: "gone" }
  | { readonly kind: "problem" };

function looksLikeRecap(body: unknown): body is SharedRecap {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  return (
    typeof v.week === "number" &&
    typeof v.headline === "string" &&
    Array.isArray(v.games) &&
    Array.isArray(v.awards) &&
    Array.isArray(v.table)
  );
}

export async function loadShared(
  fetchFn: RecapFetch,
  baseUrl: string,
  id: string,
  timeoutMs = 10_000,
): Promise<LoadedRecap> {
  if (id === "") return { kind: "gone" };
  try {
    const answer = await fetchFn(`${baseUrl}/api/v1/recaps/${encodeURIComponent(id)}`, {
      // Below "all", a signed-in owner's cookie is what opens it.
      credentials: "same-origin",
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (answer.status === 404) return { kind: "gone" };
    if (!answer.ok) return { kind: "problem" };
    const body: unknown = await answer.json();
    return looksLikeRecap(body) ? { kind: "ok", recap: body } : { kind: "problem" };
  } catch {
    return { kind: "problem" };
  }
}
