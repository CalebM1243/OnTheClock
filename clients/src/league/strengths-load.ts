/** Fetching where each team stands at each position
 * (`GET /api/v1/{sleeper|espn}/leagues/{league}/strengths`). Never throws. */
import type { StrengthsOut } from "../core/api.gen";
import {
  LOAD_TIMEOUT_MS,
  UNEXPECTED,
  failure,
  request,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedStrengths =
  | { readonly kind: "ok"; readonly strengths: StrengthsOut }
  /** Nothing to show for this league (its season is over, or it is gone): no card. */
  | { readonly kind: "none" }
  | { readonly kind: "problem"; readonly message: string };

export async function loadStrengths(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<LoadedStrengths> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/strengths`;
  const loaded = await request<LoadedStrengths>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 404 || answer.status === 409) return { kind: "none" };
      if (answer.status !== 200) {
        const failed = failure(answer.status, sent, UNEXPECTED);
        return { kind: "problem", message: "message" in failed ? failed.message : UNEXPECTED };
      }
      const body = await answer.json();
      return looksLikeStrengths(body)
        ? { kind: "ok", strengths: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
  // A lost request, or a key refused: whatever it is, one quiet row (the table says the rest).
  if (loaded.kind === "ok" || loaded.kind === "none") return loaded;
  return { kind: "problem", message: "message" in loaded ? loaded.message : UNEXPECTED };
}

export function looksLikeStrengths(body: unknown): body is StrengthsOut {
  const teams = (body as { teams?: unknown } | null)?.teams;
  return (
    Array.isArray(teams) &&
    teams.every(
      (t: unknown) =>
        typeof (t as { team?: unknown } | null)?.team === "number" &&
        Array.isArray((t as { positions?: unknown }).positions),
    )
  );
}
