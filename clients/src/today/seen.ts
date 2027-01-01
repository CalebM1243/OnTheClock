/** Which news was already there at the last visit to This week (#2875). Kept on this device,
 * per league. No browser globals here. */
import type { HeadlineOut, HeadlinesOut, NewsOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";

/** Coming back sooner than this is the same visit: the line stays. */
export const SAME_VISIT_MS = 3_600_000;

interface Kept {
  /** What the visit before this one had. */
  readonly base: readonly string[];
  readonly latest: readonly string[];
  readonly at: number;
}

/** "Most added" is dated by the server's today on every read and its place moves, so staying
 * on that list is no new change. */
const factKey = (row: NewsOut, fact: NewsOut["facts"][number]): string =>
  fact.kind === "adds"
    ? `${row.playerId}|adds`
    : `${row.day}|${row.playerId}|${fact.kind}|${fact.after ?? ""}`;

function read(storage: TextStore, key: string): Kept | null {
  try {
    const kept = JSON.parse(storage.getItem(key) ?? "null") as Partial<Kept> | null;
    return kept && Array.isArray(kept.base) && Array.isArray(kept.latest)
      ? { base: kept.base, latest: kept.latest, at: Number(kept.at) || 0 }
      : null;
  } catch {
    return null;
  }
}

/** The rows with only the facts that came since the last visit, and notes this one. A first
 * visit has nothing to count from. */
export function sinceLastVisit(
  storage: TextStore,
  league: string,
  rows: readonly NewsOut[],
  now: number,
): readonly NewsOut[] {
  const key = `otc.news-seen.${league}`;
  const was = read(storage, key);
  const latest = rows.flatMap((row) => row.facts.map((fact) => factKey(row, fact)));
  const sameVisit = was !== null && now - was.at < SAME_VISIT_MS;
  const base = was === null ? latest : sameVisit ? was.base : was.latest;
  try {
    storage.setItem(key, JSON.stringify({ base, latest, at: now } satisfies Kept));
  } catch {
    // Storage full or blocked: the next visit counts from the one before.
  }
  const seen = new Set(base);
  return rows
    .map((row) => ({ ...row, facts: row.facts.filter((f) => !seen.has(factKey(row, f))) }))
    .filter((row) => row.facts.length > 0);
}

const time = (value: unknown): string | null =>
  typeof value === "string" && !Number.isNaN(Date.parse(value)) ? value : null;

interface SeenHeadlines {
  readonly base?: unknown;
  readonly latest?: unknown;
  readonly at?: unknown;
}

function seenHeadlines(storage: TextStore, key: string): SeenHeadlines | null {
  try {
    return JSON.parse(storage.getItem(key) ?? "null") as SeenHeadlines | null;
  } catch {
    return null; // Not readable: as a first visit.
  }
}

/** The headlines written since the last visit, and notes this one: until when the source had
 * been read is all that is kept. A first visit has nothing to count from. */
export function headlinesSince(
  storage: TextStore,
  league: string,
  got: HeadlinesOut,
  now: number,
): readonly HeadlineOut[] {
  if (got.lastRead === null) return [];
  const key = `otc.headlines-seen.${league}`;
  const was = seenHeadlines(storage, key);
  const sameVisit = now - (Number(was?.at) || 0) < SAME_VISIT_MS;
  const base = time(sameVisit ? was?.base : was?.latest) ?? got.lastRead;
  try {
    storage.setItem(key, JSON.stringify({ base, latest: got.lastRead, at: now }));
  } catch {
    // Storage full or blocked: the next visit counts from the one before.
  }
  return got.headlines.filter((h) => Date.parse(h.time) > Date.parse(base));
}
