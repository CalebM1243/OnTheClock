/**
 * The open tab, kept in the browser's own history so the phone's Back button goes back a
 * tab and a reload in the same browser tab stays where it was. The tab is not in the
 * address (no `#`), only in the history entry's state, so a shared link never carries it
 * and a fresh visit opens the first tab. No browser globals here: the page passes `window`.
 */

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
  over?(onGone: () => void): { readonly back: () => void; readonly stop: () => void };
}

/** The parts of `window` this uses. */
export interface HistoryPage {
  readonly history: {
    readonly state: unknown;
    pushState(data: unknown, unused: string, url?: string | null): void;
    replaceState(data: unknown, unused: string, url?: string | null): void;
    back?(): void;
    scrollRestoration?: "auto" | "manual";
  };
  readonly scrollY?: number;
  addEventListener(type: "popstate", listener: (event: { readonly state: unknown }) => void): void;
  addEventListener(type: "pagehide" | "pageshow", listener: () => void): void;
  removeEventListener(
    type: "popstate",
    listener: (event: { readonly state: unknown }) => void,
  ): void;
  removeEventListener(type: "pagehide" | "pageshow", listener: () => void): void;
}

const MARK = "ontheclock-league-tab";
const SCROLL = "ontheclock-league-scroll";

function tabOf(state: unknown): string | null {
  if (typeof state !== "object" || state === null) return null;
  const value = state as Record<string, unknown>;
  return typeof value[MARK] === "string" ? value[MARK] : null;
}

function scrollOf(state: unknown): number | undefined {
  if (typeof state !== "object" || state === null) return undefined;
  const value = (state as Record<string, unknown>)[SCROLL];
  return typeof value === "number" ? value : undefined;
}

/** Note on the entry being left how far down it is. */
function keepScroll(page: HistoryPage): void {
  if (page.scrollY === undefined) return;
  const state = page.history.state;
  const kept = typeof state === "object" ? state : null;
  page.history.replaceState({ ...kept, [SCROLL]: page.scrollY }, "");
}

/** The browser's own restoring runs before the tab is drawn, so it lands short. It is
 * turned off while the page is open and back on as it is left, for a return from another
 * page. */
function ownScrolling(page: HistoryPage): () => void {
  const set = (value: "auto" | "manual") => (): void => {
    if (page.history.scrollRestoration !== undefined) page.history.scrollRestoration = value;
  };
  const [mine, theirs] = [set("manual"), set("auto")];
  mine();
  page.addEventListener("pagehide", theirs);
  page.addEventListener("pageshow", mine);
  return () => {
    theirs();
    page.removeEventListener("pagehide", theirs);
    page.removeEventListener("pageshow", mine);
  };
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
        onChange(tabOf(event.state), scrollOf(event.state));
      page.addEventListener("popstate", handler);
      const restore = ownScrolling(page);
      return () => {
        page.removeEventListener("popstate", handler);
        restore();
      };
    },
    over: (onGone) => {
      page.history.pushState(page.history.state, "");
      const stop = (): void => page.removeEventListener("popstate", handler);
      const handler = (): void => {
        stop();
        onGone();
      };
      page.addEventListener("popstate", handler);
      return { back: () => page.history.back?.(), stop };
    },
  };
}
