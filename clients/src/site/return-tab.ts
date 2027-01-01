/**
 * The open League tab across a sign-in (#1550). The tab is kept in the history entry
 * (league/tab-history.ts), which Google's way there and back leaves behind, so the sign-in
 * card notes it for this browser tab and the next load of the League page takes it up.
 */
export const RETURN_KEY = "ontheclock.league.return";
const MARK = "ontheclock-league-tab";

interface Page {
  readonly history: {
    readonly state: unknown;
    replaceState(data: unknown, unused: string): void;
  };
  readonly location: { readonly hash: string };
  readonly sessionStorage: {
    getItem(key: string): string | null;
    setItem(key: string, value: string): void;
    removeItem(key: string): void;
  };
}

const openTab = (page: Page): string | null => {
  const tab = (page.history.state as Record<string, unknown> | null)?.[MARK];
  return typeof tab === "string" ? tab : null;
};

/** The tab the person will be brought back to. */
export function returnTab(page: Page): string | null {
  try {
    return openTab(page) ?? page.sessionStorage.getItem(RETURN_KEY);
  } catch {
    return null; // blocked storage: the first tab, as before
  }
}

export function keepReturn(page: Page): void {
  try {
    const tab = openTab(page);
    if (tab !== null) page.sessionStorage.setItem(RETURN_KEY, tab);
  } catch {
    // Blocked storage: the first tab, as before.
  }
}

/** Once, before the page is drawn. A link's own tab, or one the entry holds, stands. */
export function takeReturn(page: Page): void {
  try {
    const tab = page.sessionStorage.getItem(RETURN_KEY);
    if (tab === null) return;
    page.sessionStorage.removeItem(RETURN_KEY);
    if (openTab(page) === null && page.location.hash === "") {
      page.history.replaceState({ [MARK]: tab }, "");
    }
  } catch {
    // Blocked storage: the first tab, as before.
  }
}
