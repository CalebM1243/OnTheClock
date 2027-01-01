/**
 * The pages this browser opened last (#2228), so site search can begin with them beside the
 * players (site/lately.ts). Kept on this device only: never sent, and forgotten on sign-out
 * (site/saved-league.ts). A blocked or full store keeps nothing, without a word.
 */
import { browserStore, type BrowserStore } from "./browser-store";

export const LATELY_PAGES_KEY = "ontheclock.lately.pages.v1";
export const MOST_PAGES = 12;

type Store = Pick<BrowserStore, "getItem" | "setItem">;

/** The page this window is on: search doesn't offer to go there. */
let here: string | null = null;

export const pageHere = (): string | null => here;

/** Addresses as search lists them ("/app/board/", "/app/league/#odds"), newest first. A page
 * of a league is kept without the league, so it opens in the one chosen then. */
export function pagesLately(store: Store = browserStore()): readonly string[] {
  try {
    const raw: unknown = JSON.parse(store.getItem(LATELY_PAGES_KEY) ?? "[]");
    return Array.isArray(raw)
      ? raw.filter((href): href is string => typeof href === "string").slice(0, MOST_PAGES)
      : [];
  } catch {
    return [];
  }
}

function write(store: Store, pages: readonly string[]): void {
  try {
    store.setItem(LATELY_PAGES_KEY, JSON.stringify(pages));
  } catch {
    // Blocked or full storage: the list is a convenience.
  }
}

export function openedPage(href: string, store: Store = browserStore()): void {
  here = href;
  // Not the front page: it is one tap away anyway, and a first visit there keeps nothing.
  if (href === "/app/") return;
  const rest = pagesLately(store).filter((was) => was !== href);
  write(store, [href, ...rest].slice(0, MOST_PAGES));
}

export const forgetPages = (store: Store = browserStore()): void => write(store, []);
