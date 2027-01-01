/**
 * The amber dot beside Account, and what a person has seen of What's new. Every page loads
 * this, so the words themselves are in whats-new-list.ts.
 */
import type { TextStore } from "../dashboard/remembered";
import { loadRemembered } from "../dashboard/remembered";
import { EARLIER_VISIT, SEEN_KEY, SIGNED_IN_NOTE } from "./signed-in-note";

/** What the dot needs of a change. */
export interface News {
  /** YYYY-MM-DD. */
  readonly date: string;
  readonly big?: boolean;
}

/** The days of the list's `big` changes (tests/whats-new.test.tsx compares the two). */
export const BIG_NEWS: readonly News[] = [
  { date: "2026-12-29", big: true },
  { date: "2026-12-28", big: true },
  { date: "2026-12-27", big: true },
  { date: "2026-12-26", big: true },
  { date: "2026-12-24", big: true },
];

export const DOT_DAYS = 14;
/** The day anyone could sign up (YYYY-MM-DD), once it is known. Changes from before it mean
 * nothing to someone who has never used the app, so What's new leaves them out for them. */
export const SIGNUP_OPENED: string | null = null;
export { SEEN_KEY };

const DAY_MS = 86_400_000;

/** What a visitor is shown: everything, except that someone signed out isn't told of
 * changes from before they could have signed up. */
export function forVisitor<Entry extends News>(
  store: TextStore,
  entries: readonly Entry[],
  opened: string | null = SIGNUP_OPENED,
): readonly Entry[] {
  if (opened === null) return entries;
  try {
    if (store.getItem(SIGNED_IN_NOTE) || loadRemembered(store).token !== "") return entries;
  } catch {
    // Blocked storage: nobody is signed in here.
  }
  return entries.filter((entry) => entry.date >= opened);
}

/**
 * The changes this person has not seen: those of the last two weeks since What's new was
 * last opened. Someone who never used the site has none, and nothing is written, so a
 * first visit leaves nothing behind; with saved data blocked there are none either.
 */
export function unseen<Entry extends News>(
  store: TextStore,
  now: Date,
  entries: readonly Entry[],
): readonly Entry[] {
  try {
    const seen =
      store.getItem(SEEN_KEY) ??
      (EARLIER_VISIT.some((key) => Boolean(store.getItem(key))) ? "" : null);
    if (seen === null) return [];
    return entries.filter((entry) => {
      const age = now.getTime() - Date.parse(`${entry.date}T00:00:00Z`);
      return entry.date > seen && age < DOT_DAYS * DAY_MS;
    });
  } catch {
    return [];
  }
}

/** Whether to show the dot beside Account: something big is unseen. */
export function hasNews(store: TextStore, now: Date, entries: readonly News[] = BIG_NEWS): boolean {
  return unseen(store, now, entries).some((entry) => entry.big === true);
}

/** The page was opened: everything on it has been seen. */
export function markNewsSeen(store: TextStore, entries: readonly News[]): void {
  try {
    store.setItem(SEEN_KEY, entries[0]?.date ?? "");
  } catch {
    // Blocked storage: there is no dot to clear.
  }
}
