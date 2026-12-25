/**
 * The League page's own league. Every tab of the page reads the chosen league from the
 * browser's storage, which all open windows share: choosing league B in another window
 * would leave "League A" in this one's title above league B's moves. So a page keeps the
 * choice it opened with until a league is chosen on it, and that choice is then saved for
 * the next visit, whole. "Your league" on the prep pages follows the saved choice, so a
 * page that shows another one leaves that record alone.
 */
import type { TextStore } from "../dashboard/remembered";
import { SETUP_KEY } from "../site/league-setup";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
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

/** `store`, with the chosen league as it is now for as long as this page is open. */
export function pageLeague(store: PageStore): PageStore {
  const mine = new Map(CHOICE_KEYS.map((key) => [key, store.getItem(key)]));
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
  };
}
