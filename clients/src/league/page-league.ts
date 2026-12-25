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
import { ESPN_CHOICE_KEY, PLATFORM_KEY, SLEEPER_CHOICE_KEY } from "./load";

const CHOICE_KEYS = [PLATFORM_KEY, SLEEPER_CHOICE_KEY, ESPN_CHOICE_KEY];

export interface PageStore extends TextStore {
  removeItem(key: string): void;
}

/** `store`, with the chosen league as it is now for as long as this page is open. */
export function pageLeague(store: PageStore): PageStore {
  const mine = new Map(CHOICE_KEYS.map((key) => [key, store.getItem(key)]));
  const isSaved = (): boolean => [...mine].every(([key, value]) => store.getItem(key) === value);
  const saveAll = (): void => {
    for (const [key, value] of mine) {
      if (value === null) store.removeItem(key);
      else store.setItem(key, value);
    }
  };
  return {
    getItem: (key) => (mine.has(key) ? (mine.get(key) ?? null) : store.getItem(key)),
    setItem: (key, value) => {
      if (mine.has(key)) {
        mine.set(key, value);
        saveAll();
      } else if (key !== SETUP_KEY || isSaved()) store.setItem(key, value);
    },
    removeItem: (key) => {
      if (mine.has(key)) mine.set(key, null);
      store.removeItem(key);
    },
  };
}
