/** The two reads of the grade page (backend `api/grade.py`). */
import type { GradeOpen, GradeOut } from "../core/api.gen";
import { keyHeaders } from "../core/ask";

export const OFFLINE = "That didn't load. Check your internet and try again.";

export type GradeFetch = (url: string, init?: RequestInit) => Promise<Response>;

export type Graded =
  | { readonly kind: "ok"; readonly grade: GradeOut }
  | { readonly kind: "refused"; readonly message: string };

/** A fetch that carries the owner's saved key, for trying the page before it opens. */
export const withKey =
  (token: string): GradeFetch =>
  (url, init) =>
    fetch(url, {
      ...init,
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...keyHeaders(location.origin, token) },
    });

/** The season whose drafts can be graded, or null where the page isn't open. */
export async function openSeason(get: GradeFetch): Promise<string | null> {
  try {
    const answer = await get("/api/v1/grade");
    return answer.ok ? ((await answer.json()) as GradeOpen).season : null;
  } catch {
    return null;
  }
}

export async function gradeDraft(
  get: GradeFetch,
  id: string,
  kind: "draft" | "league" | "any",
): Promise<Graded> {
  try {
    const answer = await get("/api/v1/grade", {
      method: "POST",
      body: JSON.stringify({ id, kind }),
    });
    const body: unknown = await answer.json();
    if (answer.ok) return { kind: "ok", grade: body as GradeOut };
    const detail = (body as { detail?: unknown }).detail;
    return { kind: "refused", message: typeof detail === "string" ? detail : OFFLINE };
  } catch {
    return { kind: "refused", message: OFFLINE };
  }
}
