/**
 * The open tab, kept in the browser's own history so the phone's Back button goes back a
 * tab and a reload in the same browser tab stays where it was. The tab is not in the
 * address (no `#`), only in the history entry's state, so a shared link never carries it
 * and a fresh visit opens the first tab. No browser globals here: the page passes `window`.
 */

import { PLACE, placeIn } from "../site/place";
import type { Over } from "../ui/back-closes";

export interface TabHistory {
  /** The tab the current history entry holds (`null`: none, a fresh visit). */
  current(): string | null;
  /** Open `tab` as a new history entry. */
  push(tab: string): void;
  /** Say that the current entry is `tab`, without adding one. */
  replace(tab: string): void;
  /** `onChange` is called with the entry's tab when Back or Forward lands on one, and
   * how far down it was scrolled when it was left (where known); returns how to stop.
   * While someone listens, the browser leaves the scrolling to them. */
  listen(onChange: (tab: string | null, scrollY?: number) => void): () => void;
  /** Something opened over the tab (the player view) takes a history entry of its own, so
   * Back closes it: `onGone` is called once it is left, by Back or by `back()`. */
  over?: Over;
}

/** The parts of `window` this uses. */
export interface HistoryPage {
  readonly history: {
    readonly state: unknown;
    go?(delta: number): void;
    pushState(data: unknown, unused: string, url?: string | null): void;
    replaceState(data: unknown, unused: string, url?: string | null): void;
    back?(): void;
    scrollRestoration?: "auto" | "manual";
  };
  readonly scrollY?: number;
  addEventListener(type: "popstate", listener: PopListener, capture?: boolean): void;
  removeEventListener(type: "popstate", listener: PopListener, capture?: boolean): void;
}

type PopListener = (event: { readonly state: unknown; stopImmediatePropagation?(): void }) => void;

const MARK = "ontheclock-league-tab";
/** How many entries of things opened over the page the current one stands on, itself
 * included. It is in the entry, so a reload with something open still knows. */
const OVER = "ontheclock-over";
/** The entry has an address of its own (a player's page), so a reload or Forward that lands
 * on it takes it up again in place of adding another. */
const ADDRESSED = "ontheclock-addressed";

const addressed = (state: unknown): boolean =>
  typeof state === "object" && state !== null && ADDRESSED in state;

/** Put an entry of its own over the page, or take up the one that is already there. */
function takeEntry(page: HistoryPage, url: string | undefined): void {
  const under = page.history.state;
  if (url !== undefined && addressed(under)) {
    page.history.replaceState(under, "", url);
    return;
  }
  const state = typeof under === "object" ? (under as Record<string, unknown> | null) : null;
  // The mark is the addressed entry's own: what stands over it doesn't take it along.
  const others = Object.entries(state ?? {}).filter(([key]) => key !== ADDRESSED);
  const kept = Object.fromEntries(others);
  if (url !== undefined) kept[ADDRESSED] = true;
  page.history.pushState({ ...kept, [OVER]: overOf(under) + 1 }, "", url ?? null);
}

function overOf(state: unknown): number {
  if (typeof state !== "object" || state === null) return 0;
  const value = (state as Record<string, unknown>)[OVER];
  return typeof value === "number" ? value : 0;
}

function tabOf(state: unknown): string | null {
  if (typeof state !== "object" || state === null) return null;
  const value = state as Record<string, unknown>;
  return typeof value[MARK] === "string" ? value[MARK] : null;
}

/** Note on the entry being left how far down it is, where site/place.ts notes it while the
 * page is read: one left with Back has only that. */
function keepScroll(page: HistoryPage): void {
  if (page.scrollY === undefined) return;
  const state = page.history.state;
  const kept = typeof state === "object" ? state : null;
  page.history.replaceState({ ...kept, [PLACE]: page.scrollY }, "");
}

/** The browser's own restoring runs before the tab is drawn, so it lands short. It is
 * turned off while the page is open; coming back from another page is site/place.ts's. */
function ownScrolling({ history }: HistoryPage): () => void {
  const set = (value: "auto" | "manual"): void => {
    if (history.scrollRestoration !== undefined) history.scrollRestoration = value;
  };
  set("manual");
  return () => set("auto");
}

interface Standing {
  dropped: boolean;
  readonly stop: () => void;
}

/** What stands over each page, the last one opened on top: a Back closes only that. */
const standing = new WeakMap<HistoryPage, Standing[]>();

function overPage(page: HistoryPage): Over {
  return (onGone, url) => {
    const stack = standing.get(page) ?? [];
    standing.set(page, stack);
    takeEntry(page, url);
    const stop = (): void => {
      page.removeEventListener("popstate", handler);
      const at = stack.indexOf(entry);
      if (at >= 0) stack.splice(at, 1);
    };
    const handler = (): void => {
      // The ones under it hear this Back first, while they are not on top.
      if (stack[stack.length - 1] !== entry) return;
      stop();
      if (!entry.dropped) onGone();
      if (stack[stack.length - 1]?.dropped) page.history.back?.();
    };
    const entry: Standing = { dropped: false, stop };
    stack.push(entry);
    page.addEventListener("popstate", handler);
    const drop = (): void => {
      if (entry.dropped || !stack.includes(entry)) return;
      entry.dropped = true;
      // One step at a time: a second one waits until the first has landed.
      if (stack[stack.length - 1] === entry) page.history.back?.();
    };
    const readdress = (to: string): void => {
      if (stack[stack.length - 1] === entry) page.history.replaceState(page.history.state, "", to);
    };
    return { back: () => page.history.back?.(), stop, drop, readdress };
  };
}

/** Before the page goes back to where it was: leave every entry that stands over it (also
 * one left from before a reload), unheard by anyone else, then run `then`. */
export function closeAllOver(page: HistoryPage, then: () => void): void {
  const stack = standing.get(page) ?? [];
  const steps = Math.max(stack.length, overOf(page.history.state));
  if (steps === 0 || page.history.go === undefined) {
    then();
    return;
  }
  for (const entry of [...stack]) entry.stop();
  const landed: PopListener = (event) => {
    page.removeEventListener("popstate", landed, true);
    event.stopImmediatePropagation?.();
    then();
  };
  page.addEventListener("popstate", landed, true);
  page.history.go(-steps);
}

export function browserTabHistory(page: HistoryPage): TabHistory {
  return {
    current: () => tabOf(page.history.state),
    push: (tab) => {
      keepScroll(page);
      page.history.pushState({ [MARK]: tab }, "");
    },
    replace: (tab) => page.history.replaceState({ [MARK]: tab }, ""),
    listen: (onChange) => {
      const handler = (event: { readonly state: unknown }): void =>
        onChange(tabOf(event.state), placeIn(event.state));
      page.addEventListener("popstate", handler);
      const restore = ownScrolling(page);
      return () => {
        page.removeEventListener("popstate", handler);
        restore();
      };
    },
    over: overPage(page),
  };
}
