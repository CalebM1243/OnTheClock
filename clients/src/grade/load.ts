/** The two reads of the grade page (backend `api/grade.py`). */
import type { GradeOpen, GradeOut } from "../core/api.gen";
import { keyHeaders } from "../core/ask";
import { errorText, UNREACHABLE } from "../core/words";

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

/** Whether drafts can be graded: of which season, not yet, or unknown as it didn't load. */
export type Season =
  | { readonly kind: "open"; readonly season: string }
  | { readonly kind: "closed" }
  | { readonly kind: "failed"; readonly message: string };

export async function openSeason(get: GradeFetch): Promise<Season> {
  try {
    const answer = await get("/api/v1/grade");
    if (answer.status === 404) return { kind: "closed" };
    if (!answer.ok) return { kind: "failed", message: errorText(answer.status) };
    return { kind: "open", season: ((await answer.json()) as GradeOpen).season };
  } catch {
    return { kind: "failed", message: UNREACHABLE };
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
