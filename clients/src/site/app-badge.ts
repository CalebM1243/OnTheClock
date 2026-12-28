/**
 * The number on the app's icon (issue #2041): the jobs This week lists, added up over the
 * person's leagues. Each league's jobs are kept on this device with the time each one dies
 * (its kickoff or claim time), so a number doesn't outlive its jobs. app-mode.js reads the
 * same entry when the app comes to the front, and sw.js the "switched off" mark. Where the
 * browser has no badge, blocks storage or refuses, nothing happens. Jobs only, never news.
 */
import type { TextStore } from "../dashboard/remembered";

export const BADGE_KEY = "ontheclock.badge.v1";
/** The cache sw.js reads (`RECORD` there) and its entry that says "no number". */
const RECORD = "otc-installed";
const OFF_ENTRY = "/app/no-badge";

interface LeagueJobs {
  /** When each job has to be done (ms); null: no time is known. */
  readonly dues: readonly (number | null)[];
  /** When they were listed (ms). */
  readonly at: number;
}

interface Kept {
  readonly off?: boolean;
  readonly leagues: Readonly<Record<string, LeagueJobs>>;
}

export interface Badger {
  setAppBadge?: (count: number) => Promise<void>;
  clearAppBadge?: () => Promise<void>;
}

const ours = (): Badger => navigator;

export const canBadge = (badger: Badger = ours()): boolean =>
  typeof badger.setAppBadge === "function";

function load(store: TextStore): Kept {
  try {
    const kept = JSON.parse(store.getItem(BADGE_KEY) ?? "null") as Partial<Kept> | null;
    return { off: kept?.off === true, leagues: kept?.leagues ?? {} };
  } catch {
    return { leagues: {} }; // blocked or damaged: as with nothing kept
  }
}

/** A job already past its time when it was listed stays until it is listed no more. */
const alive = (league: LeagueJobs, now: number): number =>
  league.dues.filter((due) => due === null || due <= league.at || due > now).length;

export function jobsWaiting(store: TextStore, now: number): number {
  const { off, leagues } = load(store);
  if (off) return 0;
  return Object.values(leagues).reduce((all, league) => all + alive(league, now), 0);
}

function show(count: number, badger: Badger): void {
  const done = count > 0 ? badger.setAppBadge?.(count) : badger.clearAppBadge?.();
  void done?.catch(() => undefined); // not allowed (no alerts on an iPhone): no number
}

/** Read, change and write in one step, so two tabs don't undo each other; then show. */
function change(store: TextStore, make: (was: Kept) => Kept, now: number, badger: Badger): void {
  try {
    store.setItem(BADGE_KEY, JSON.stringify(make(load(store))));
  } catch {
    return; // full or blocked: better no number than a wrong one
  }
  show(jobsWaiting(store, now), badger);
}

export function setJobs(
  store: TextStore,
  league: string,
  dues: readonly (number | null)[],
  now: number,
  badger: Badger = ours(),
): void {
  if (!canBadge(badger)) return;
  const next = (was: Kept): Kept => ({
    ...was,
    leagues: { ...was.leagues, [league]: { dues, at: now } },
  });
  change(store, next, now, badger);
}

/** Forget leagues the person no longer has. */
export function keepLeagues(
  store: TextStore,
  keys: readonly string[],
  now: number,
  badger: Badger = ours(),
): void {
  if (!canBadge(badger)) return;
  const next = (was: Kept): Kept => ({
    ...was,
    leagues: Object.fromEntries(Object.entries(was.leagues).filter(([key]) => keys.includes(key))),
  });
  change(store, next, now, badger);
}

/** Signing out and switching accounts. The switch itself is this device's, and stays. */
export function clearJobs(store: TextStore, badger: Badger = ours()): void {
  if (!canBadge(badger)) return;
  change(store, (was) => ({ ...was, leagues: {} }), 0, badger);
}

export const badgeOn = (store: TextStore): boolean => !load(store).off;

/** The worker can't read the page's storage, so it gets a mark of its own. */
async function tellWorker(on: boolean): Promise<void> {
  try {
    const cache = await caches.open(RECORD);
    if (on) await cache.delete(OFF_ENTRY);
    else await cache.put(OFF_ENTRY, new Response("off"));
  } catch {
    // No caches: there is no worker to tell.
  }
}

export function switchBadge(
  store: TextStore,
  on: boolean,
  now: number,
  badger: Badger = ours(),
): Promise<void> {
  change(store, (was) => ({ ...was, off: !on }), now, badger);
  return tellWorker(on);
}
