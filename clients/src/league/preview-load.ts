/** This week's preview (`GET .../preview`). Read-only. */
import type { PreviewOut } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, UNEXPECTED, type Failure } from "./load";
import type { LeagueFetch, Platform } from "./load";

export type LoadedPreview = { readonly kind: "ok"; readonly preview: PreviewOut } | Failure;

const NOT_THERE = "We couldn't find this week's matchup. Try again in a few minutes.";

/** Never throws. */
export function loadPreview(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username: string | null,
): Promise<LoadedPreview> {
  const user = platform === "sleeper" ? `?${new URLSearchParams({ user: username ?? "" })}` : "";
  return request<LoadedPreview>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/preview${user}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_THERE);
      const body = (await answer.json()) as PreviewOut | null;
      return Array.isArray(body?.sentences)
        ? { kind: "ok", preview: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}
