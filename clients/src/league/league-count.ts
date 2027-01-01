/**
 * How many leagues the person is in, as far as this browser knows: from two on, a visit
 * opens on all of them (issue #1348). Apart from all-leagues.ts, which loads later.
 */
import type { TextStore } from "../dashboard/remembered";
import { loadChoice, TYPED_USER_KEY, validUsername, type Platform } from "./load";

export const LEAGUES_ID = "leagues";
/** "Your players": the same leagues' players in one list (issue #2036). */
export const PLAYERS_ID = "your-players";
export const PLAYERS_LABEL = "Your players";
/** The pages about all leagues, not one. */
export const isAllLeagues = (view: unknown): boolean => view === LEAGUES_ID || view === PLAYERS_ID;
export const LEAGUES_LABEL = "Your leagues";

/** What a read of both sites' lists says of the count. */
interface Counted {
  readonly leagues: readonly { readonly over: boolean; readonly platform: Platform }[];
  readonly failed: readonly unknown[];
  readonly needsKey: unknown;
}

/** The league pages kept in this browser as "how many leagues", so a later visit knows
 * whether to open on all of them: `{ n, at }`. */
export const COUNT_KEY = "ontheclock.league.count.v1";
const COUNT_FOR_MS = 7 * 24 * 3600 * 1000;

interface Count {
  readonly n: number;
  readonly at: number;
  /** How many of them each site's list had, as far as one has come back. */
  readonly sites?: Readonly<Partial<Record<Platform, number>>>;
}

export function readCount(store: TextStore): Count | null {
  try {
    const kept = JSON.parse(store.getItem(COUNT_KEY) ?? "null") as Partial<
      Record<keyof Count, unknown>
    > | null;
    if (typeof kept?.n !== "number" || typeof kept.at !== "number") return null;
    const { n, at, sites } = kept;
    return typeof sites === "object" && sites !== null ? { n, at, sites } : { n, at };
  } catch {
    return null;
  }
}

function writeCount(store: TextStore, count: Count): void {
  try {
    store.setItem(COUNT_KEY, JSON.stringify(count));
  } catch {
    // Not kept: the page opens on the last league, as before.
  }
}

/** How many leagues this browser knows of, at least one. */
export const knownLeagues = (store: TextStore): number => readCount(store)?.n || 1;

/** Two leagues or more, as far as this browser knows. */
export const hasSeveral = (store: TextStore): boolean => (readCount(store)?.n ?? 0) > 1;

/** Not known, or known a week ago. "One or none" is only good for the visit that found it:
 * the next one may be after a second league was connected. */
export function countIsOld(store: TextStore, now: number): boolean {
  const kept = readCount(store);
  return kept === null || kept.n < 2 || now - kept.at > COUNT_FOR_MS;
}

/** One site's list came back for some other reason: it can raise the count without asking
 * anything. Only a full count lowers it. */
export function sawList(store: TextStore, site: Platform, playing: number, now: number): void {
  const kept = readCount(store);
  const sites = { ...kept?.sites, [site]: playing };
  const n = Math.max(
    kept?.n ?? 0,
    Object.values(sites).reduce((sum, one) => sum + one, 0),
  );
  writeCount(store, { n, at: n > (kept?.n ?? 0) ? now : (kept?.at ?? now), sites });
}

/** The league choice changed: count again at the next chance. What is known stays. */
export function countAgain(store: TextStore): void {
  const kept = readCount(store);
  if (kept !== null) writeCount(store, { ...kept, at: 0 });
}

/** A site was disconnected: its leagues no longer count, and the rest is counted again. */
export function countWithout(store: TextStore, site: Platform): void {
  const kept = readCount(store);
  if (kept === null) return;
  const { [site]: gone = 0, ...sites } = kept.sites ?? {};
  writeCount(store, { n: Math.max(0, kept.n - gone), at: 0, sites });
}

/** The leagues being played; once none is, the finished ones, each with its end to look at.
 * Nothing is kept from a list that came back in part. */
export function rememberCount(store: TextStore, mine: Counted, now: number): void {
  if (mine.failed.length > 0 || mine.needsKey !== null) return;
  const playing = mine.leagues.filter((league) => !league.over);
  const counted = playing.length > 0 ? playing : mine.leagues;
  const sites: Partial<Record<Platform, number>> = {};
  for (const { platform } of counted) sites[platform] = (sites[platform] ?? 0) + 1;
  writeCount(store, { n: counted.length, at: now, sites });
}

/** Whose Sleeper leagues to list: the chosen league's, or the name last searched for. */
export function myUsername(store: TextStore): string | null {
  const chosen = loadChoice(store)?.username;
  if (chosen !== undefined) return chosen;
  const typed = store.getItem(TYPED_USER_KEY) ?? "";
  return validUsername(typed) ? typed.trim() : null;
}
