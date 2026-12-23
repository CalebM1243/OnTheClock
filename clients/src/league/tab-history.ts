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
  /** `onChange` is called with the entry's tab when Back or Forward lands on one;
   * returns how to stop. */
  listen(onChange: (tab: string | null) => void): () => void;
}

/** The parts of `window` this uses. */
export interface HistoryPage {
  readonly history: {
    readonly state: unknown;
    pushState(data: unknown, unused: string, url?: string | null): void;
    replaceState(data: unknown, unused: string, url?: string | null): void;
  };
  addEventListener(type: "popstate", listener: (event: { readonly state: unknown }) => void): void;
  removeEventListener(
    type: "popstate",
    listener: (event: { readonly state: unknown }) => void,
  ): void;
}

const MARK = "ontheclock-league-tab";

function tabOf(state: unknown): string | null {
  if (typeof state !== "object" || state === null) return null;
  const value = state as Record<string, unknown>;
  return typeof value[MARK] === "string" ? value[MARK] : null;
}

export function browserTabHistory(page: HistoryPage): TabHistory {
  return {
    current: () => tabOf(page.history.state),
    push: (tab) => page.history.pushState({ [MARK]: tab }, ""),
    replace: (tab) => page.history.replaceState({ [MARK]: tab }, ""),
    listen: (onChange) => {
      const handler = (event: { readonly state: unknown }): void => onChange(tabOf(event.state));
      page.addEventListener("popstate", handler);
      return () => page.removeEventListener("popstate", handler);
    },
  };
}
