/** Reading a league's season preview (issue #2714). */
import type { SeasonPreviewOut } from "../core/api.gen";
import {
  failure,
  LOAD_TIMEOUT_MS,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedPreview =
  | { readonly kind: "ok"; readonly preview: SeasonPreviewOut }
  /** No preview for this league, and why. */
  | { readonly kind: "none"; readonly message: string }
  | Failure;

const ESPN_404 =
  "Nothing from ESPN yet. The extension sends your league after it reads it on ESPN: " +
  "open any page of the league while signed in to ESPN, give it a minute, then press Try again.";

function looksLikePreview(body: unknown): body is SeasonPreviewOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return Array.isArray(value.teams) && typeof value.regularWeeks === "number";
}

async function refusal(answer: { json: () => Promise<unknown> }): Promise<string | null> {
  const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
  return typeof body?.detail === "string" ? body.detail : null;
}

/** Never throws. */
export function loadPreview(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string,
): Promise<LoadedPreview> {
  const user =
    platform === "sleeper" && username !== "" ? `?user=${encodeURIComponent(username)}` : "";
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/season-preview${user}`;
  return request<LoadedPreview>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const message = await refusal(answer);
        if (message !== null) return { kind: "none", message };
      }
      if (answer.status !== 200)
        return failure(answer.status, sent, platform === "sleeper" ? SLEEPER_404 : ESPN_404);
      const body = await answer.json();
      return looksLikePreview(body)
        ? { kind: "ok", preview: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
