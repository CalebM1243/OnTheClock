/**
 * The League page's own league. Every tab of the page reads the chosen league from the
 * browser's storage, which all open windows share: choosing league B in another window
 * would leave "League A" in this one's title above league B's moves. So a page keeps the
 * choice it opened with until a league is chosen on it, and that choice is then saved for
 * the next visit, whole. "Your league" on the prep pages follows the saved choice, so a
 * page that shows another one leaves that record alone. A reload keeps the page's league too
 * (`keepForReload`): with one on screen and another saved, it would come back as the other.
 */
import type { TextStore } from "../dashboard/remembered";
import type { BrowserStore } from "../site/browser-store";
import { SETUP_KEY } from "../site/league-setup";
import { lastForgotten, TAB_LEAGUE_KEY } from "../site/saved-league";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  PLATFORM_KEY,
  SLEEPER_CHOICE_KEY,
  type LeagueChoice,
} from "./load";

const CHOICE_KEYS = [PLATFORM_KEY, SLEEPER_CHOICE_KEY, ESPN_CHOICE_KEY];

export interface PageStore extends TextStore {
  removeItem(key: string): void;
}

/** Whether `next` is the same league as `before`, which had no name yet. */
function onlyNames(before: string | null | undefined, next: string): boolean {
  const read = (text: string | null | undefined): LeagueChoice | null =>
    loadChoice({ getItem: () => text ?? null });
  const [old, named] = [read(before), read(next)];
  if (old === null || named === null || old.name !== undefined) return false;
  return old.leagueId === named.leagueId && old.username === named.username;
}

type Kept = Map<string, string | null>;

const keptIn = (store: TextStore): Kept =>
  new Map(CHOICE_KEYS.map((key) => [key, store.getItem(key)]));

/** Notes the page's league in this tab's own storage as the page is left, if it isn't the
 * saved one: `reloadedLeague` reads it when the page was only loaded again. */
export function keepForReload(page: TextStore, store: TextStore, tab: PageStore): void {
  const mine = keptIn(page);
  if ([...mine].every(([key, value]) => store.getItem(key) === value)) return;
  tab.setItem(TAB_LEAGUE_KEY, JSON.stringify(Object.fromEntries(mine)));
}

/** What `keepForReload` noted, and the note is gone. `null` when the page was opened another
 * way, or its league has been forgotten since (signing out, "Delete my data"). */
export function reloadedLeague(store: TextStore, tab: PageStore, reloaded: boolean): Kept | null {
  try {
    const noted = JSON.parse(tab.getItem(TAB_LEAGUE_KEY) ?? "null") as unknown;
    tab.removeItem(TAB_LEAGUE_KEY);
    if (!reloaded || typeof noted !== "object" || noted === null) return null;
    const kept = keptIn({
      getItem: (key) => {
        const value: unknown = Reflect.get(noted, key);
        return typeof value === "string" && store.getItem(key) !== null ? value : null;
      },
      setItem: () => undefined,
    });
    const platform = loadPlatform({ getItem: (key) => kept.get(key) ?? null });
    const league = platform === "espn" ? ESPN_CHOICE_KEY : SLEEPER_CHOICE_KEY;
    return (kept.get(league) ?? null) === null ? null : kept;
  } catch {
    return null; // damaged or blocked: the saved league
  }
}

/** `store`, with the chosen league as it is now (or as it was before a reload) for as long as
 * this page is open. */
export function pageLeague(store: BrowserStore, before: Kept | null = null): BrowserStore {
  const mine = before ?? keptIn(store);
  const isSaved = (): boolean => [...mine].every(([key, value]) => store.getItem(key) === value);
  /** Saves the choice whole. A league forgotten in another window since (signing out, "Delete
   * my data") is forgotten here too, and one chosen only there is kept. */
  const choose = (chosen: string, value: string): void => {
    for (const key of [SLEEPER_CHOICE_KEY, ESPN_CHOICE_KEY]) {
      const saved = store.getItem(key);
      if (saved === null || mine.get(key) === null) mine.set(key, saved);
    }
    mine.set(chosen, value);
    for (const [key, kept] of mine) {
      if (kept === null) store.removeItem(key);
      else store.setItem(key, kept);
    }
  };
  return {
    getItem: (key) => (mine.has(key) ? (mine.get(key) ?? null) : store.getItem(key)),
    setItem: (key, value) => {
      if (!mine.has(key)) {
        if (key !== SETUP_KEY || isSaved()) store.setItem(key, value);
      } else if (key === SLEEPER_CHOICE_KEY && onlyNames(mine.get(key), value)) {
        // Read late, not chosen: another window's newer choice stays the saved one.
        if (store.getItem(key) === mine.get(key)) store.setItem(key, value);
        mine.set(key, value);
      } else choose(key, value);
    },
    removeItem: (key) => {
      if (mine.has(key)) mine.set(key, null);
      store.removeItem(key);
    },
    // Forgetting a person here finds the keys no list can hold by it (site/saved-league.ts).
    keys: () => store.keys(),
  };
}

/** Whether this page was loaded again, rather than opened or come back to. */
export function wasReloaded(): boolean {
  const [opened] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  return opened?.type === "reload";
}

/** The League page's store in a browser: `pageLeague`, kept over a reload of this tab. */
export function tabLeague(
  page: Window,
  store: BrowserStore,
  reloaded: () => boolean,
): BrowserStore {
  let before: Kept | null = null;
  try {
    before = reloadedLeague(store, page.sessionStorage, reloaded());
  } catch {
    // Blocked: a reload opens the saved league.
  }
  const mine = pageLeague(store, before);
  const opened = lastForgotten(store);
  page.addEventListener("pagehide", () => {
    try {
      // Someone signed out since: this page's league was theirs.
      if (lastForgotten(store) !== opened) page.sessionStorage.removeItem(TAB_LEAGUE_KEY);
      else keepForReload(mine, store, page.sessionStorage);
    } catch {
      // Blocked or full: the same.
    }
  });
  return mine;
}
