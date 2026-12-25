/**
 * How many leagues the person is in, as far as this browser knows: from two on, a visit
 * opens on all of them (issue #1348). Apart from all-leagues.ts, which loads later.
 */
import type { TextStore } from "../dashboard/remembered";

export const LEAGUES_ID = "leagues";
export const LEAGUES_LABEL = "Your leagues";

/** What a read of both sites' lists says of the count. */
interface Counted {
  readonly leagues: readonly { readonly over: boolean }[];
  readonly failed: readonly unknown[];
  readonly needsKey: unknown;
}

/** The league pages kept in this browser as "how many leagues", so a later visit knows
 * whether to open on all of them: `{ n, at }`. */
export const COUNT_KEY = "ontheclock.league.count.v1";
const COUNT_FOR_MS = 7 * 24 * 3600 * 1000;

function readCount(store: TextStore): { readonly n: number; readonly at: number } | null {
  try {
    const kept = JSON.parse(store.getItem(COUNT_KEY) ?? "null") as { n?: unknown; at?: unknown };
    return typeof kept?.n === "number" && typeof kept.at === "number"
      ? { n: kept.n, at: kept.at }
      : null;
  } catch {
    return null;
  }
}

/** Two leagues or more, as far as this browser knows. */
export const hasSeveral = (store: TextStore): boolean => (readCount(store)?.n ?? 0) > 1;

/** Not known, or known a week ago. */
export function countIsOld(store: TextStore, now: number): boolean {
  const kept = readCount(store);
  return kept === null || now - kept.at > COUNT_FOR_MS;
}

/** Another account or league was added: the kept count no longer covers them all, so it is
 * read again at once rather than next week. */
export function ageCount(store: TextStore): void {
  const kept = readCount(store);
  if (kept === null) return;
  try {
    store.setItem(COUNT_KEY, JSON.stringify({ n: kept.n, at: 0 }));
  } catch {
    // Not kept: counted again next week.
  }
}

/** Nothing is kept from a list that came back in part. */
export function rememberCount(store: TextStore, mine: Counted, now: number): void {
  if (mine.failed.length > 0 || mine.needsKey !== null) return;
  const n = mine.leagues.filter((league) => !league.over).length;
  try {
    store.setItem(COUNT_KEY, JSON.stringify({ n, at: now }));
  } catch {
    // Not kept: the page opens on the last league, as before.
  }
}
