/** Bye weeks beside the players of a team (issue #2110): read once when a draft opens on
 * the website, and once for the extension's panel in ESPN's room (#2810). */
import { ask, unanswered } from "./ask";
import type { TagsFetch } from "./tags";

export const BYES_PATH = "/api/v1/nfl/byes";
export const BYES_TIMEOUT_MS = 10_000;

/** The schedule's season and each club's week off. */
export interface ByeList {
  readonly season: string;
  readonly byes: Readonly<Partial<Record<string, number>>>;
}

function readByes(value: unknown): ByeList | null {
  const { season, byes } = (value ?? {}) as { season?: unknown; byes?: unknown };
  if (typeof season !== "string" || typeof byes !== "object" || byes === null) return null;
  return Object.values(byes).every((week) => Number.isInteger(week))
    ? { season, byes: byes as ByeList["byes"] }
    : null;
}

/** Never throws; null when there is no list to show. */
export async function loadByes(
  fetchFn: TagsFetch,
  baseUrl: string,
  token: string,
): Promise<ByeList | null> {
  const got = await ask(fetchFn, baseUrl, token, BYES_PATH, {}, BYES_TIMEOUT_MS, async (answer) =>
    answer.status === 200 ? readByes(await answer.json()) : null,
  );
  return unanswered(got) ? null : got;
}

/** A club's bye week; null without a list for the draft's season, or without a club. */
export function byeOf(list: ByeList | null, season: string, club: string | null): number | null {
  if (list === null || list.season !== season || club === null) return null;
  return list.byes[club] ?? null;
}

/** Fewer players than this and no week is worth naming. */
const TEAM_FROM = 6;

/** The week with the most of these players off, the earlier of two alike; null for a small
 * team and when no week has more than two. */
export function mostOff(
  weeks: readonly (number | null)[],
): { readonly week: number; readonly count: number } | null {
  if (weeks.length < TEAM_FROM) return null;
  const counts = new Map<number, number>();
  for (const week of weeks) if (week !== null) counts.set(week, (counts.get(week) ?? 0) + 1);
  const [week, count] = [...counts].sort(([a, m], [b, n]) => n - m || a - b)[0] ?? [0, 0];
  return count > 2 ? { week, count } : null;
}
