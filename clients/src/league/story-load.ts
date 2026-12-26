/**
 * Fetching a finished week's facts and recap text
 * (`GET /api/v1/{sleeper|espn}/leagues/{league}/story?week=N`). Never throws.
 */
import type { WeekStory } from "../core/api.gen";
import {
  ESPN_HISTORY_404,
  LOAD_TIMEOUT_MS,
  SLEEPER_404,
  UNEXPECTED,
  failure,
  request,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";
import { noRecapSentence } from "./season-over";

export type LoadedStory =
  | { readonly kind: "ok"; readonly story: WeekStory }
  /** The league has no finished week to tell (the answer is a 409). */
  | { readonly kind: "none"; readonly message: string }
  | Failure;

export const NOTHING_YET =
  "No week of this league has finished yet. The recap appears once a week's games are over.";

export function loadStory(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  week: number | null,
  username = "",
  timeoutMs = LOAD_TIMEOUT_MS,
  /** Ask for Claude's version too: its writing starts when nobody has yet. */
  style: "friendly" | "roast" | null = null,
): Promise<LoadedStory> {
  const asked = new URLSearchParams();
  if (week !== null) asked.set("week", String(week));
  if (platform === "sleeper" && username !== "") asked.set("user", username);
  if (style !== null) asked.set("style", style);
  const query = asked.size === 0 ? "" : `?${asked.toString()}`;
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/story${query}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_HISTORY_404;
  return request<LoadedStory>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer, sent) => {
      if (answer.status === 409) {
        const said = noRecapSentence(await answer.json().catch(() => null));
        return { kind: "none", message: said ?? NOTHING_YET };
      }
      if (answer.status !== 200) return failure(answer.status, sent, notFound);
      const body = await answer.json();
      return looksLikeStory(body)
        ? { kind: "ok", story: body }
        : { kind: "problem", message: UNEXPECTED };
    },
    timeoutMs,
  );
}

export function looksLikeStory(body: unknown): body is WeekStory {
  if (typeof body !== "object" || body === null) return false;
  const v = body as Record<string, unknown>;
  const recap = v.recap as Record<string, unknown> | null | undefined;
  return (
    typeof v.week === "number" &&
    Array.isArray(v.finishedWeeks) &&
    Array.isArray(v.games) &&
    Array.isArray(v.table) &&
    Array.isArray(v.awards) &&
    typeof recap === "object" &&
    recap !== null &&
    typeof recap.headline === "string" &&
    typeof recap.chat === "string" &&
    typeof recap.ai === "string" &&
    Array.isArray(recap.games)
  );
}
