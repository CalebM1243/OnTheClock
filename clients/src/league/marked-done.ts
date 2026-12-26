/**
 * Jobs the person says they have done where we can't see it (issue #1714): a claim put in on
 * Sleeper, and anything changed in the ESPN app before the league is read again. Kept on this
 * device only, per account, league and week. A mark ends by itself when it could be wrong: a
 * Sleeper claim's once the claim has run, an ESPN one's once the league has been read on ESPN
 * after it was made, and all of them when the week turns. No browser globals here.
 */
import type { TextStore } from "../dashboard/remembered";
import type { Platform } from "./load";

export const DONE_KEY = "ontheclock.league.done.v1";
/** The most marks kept, the newest of them. */
const KEPT = 80;

export interface Whose {
  readonly storage: TextStore;
  /** A mark of the access key or account, `null` while neither is known. */
  readonly who: string | null;
  readonly platform: Platform;
  readonly leagueId: string;
}

/** The league as it is shown now. */
export interface Shown {
  readonly week: number;
  /** ESPN: when the league was last read there. */
  readonly read: string | null;
  readonly now: number;
}

interface Entry {
  readonly who: string | null;
  readonly platform: string;
  readonly league: string;
  readonly week: number;
  readonly key: string;
  /** When the marked claim runs (ms), `null` where no time is known. */
  readonly runs: number | null;
  /** The ESPN read the page showed when it was marked. */
  readonly read: string | null;
}

/** What storage would not take, kept until the page closes. */
let held: readonly Entry[] | null = null;

/** For tests: a new page. */
export function forgetHeld(): void {
  held = null;
}

function entries(store: TextStore): readonly Entry[] {
  if (held !== null) return held;
  try {
    const all: unknown = JSON.parse(store.getItem(DONE_KEY) ?? "[]");
    return Array.isArray(all)
      ? all.filter((e): e is Entry => typeof e === "object" && e !== null)
      : [];
  } catch {
    return [];
  }
}

function save(store: TextStore, all: readonly Entry[]): void {
  const kept = all.slice(-KEPT);
  try {
    store.setItem(DONE_KEY, JSON.stringify(kept));
    held = null;
  } catch {
    held = kept;
  }
}

const sameLeague = (e: Entry, whose: Whose): boolean =>
  e.who === whose.who && e.platform === whose.platform && e.league === whose.leagueId;

/** Whether the ESPN league has been read again since the mark was made. */
const readSince = (e: Entry, read: string | null): boolean =>
  e.platform === "espn" &&
  read !== null &&
  e.read !== null &&
  Date.parse(read) > Date.parse(e.read);

const stands = (e: Entry, shown: Shown): boolean =>
  e.week === shown.week && (e.runs === null || shown.now < e.runs) && !readSince(e, shown.read);

/** The jobs marked done that still stand. */
export function marksOf(whose: Whose, shown: Shown): ReadonlySet<string> {
  return new Set(
    entries(whose.storage)
      .filter((e) => sameLeague(e, whose) && stands(e, shown))
      .map((e) => e.key),
  );
}

export function addMark(whose: Whose, shown: Shown, key: string, runs: number | null): void {
  const { who, platform, leagueId: league } = whose;
  const others = entries(whose.storage).filter((e) => !(sameLeague(e, whose) && e.key === key));
  const { week, read } = shown;
  save(whose.storage, [...others, { who, platform, league, week, key, runs, read }]);
}

export function dropMark(whose: Whose, key: string): void {
  save(
    whose.storage,
    entries(whose.storage).filter((e) => !(sameLeague(e, whose) && e.key === key)),
  );
}
