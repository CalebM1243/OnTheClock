/**
 * The browser's `localStorage`, safe to use (issue #1220). With cookies or site data
 * blocked, merely reading `window.localStorage` throws, and every page reads it first: it
 * stayed on "Opening…" for good. Every page takes its storage from here. Where the browser
 * won't save, what is written is kept in memory until the page is closed.
 */

/** The part of `Storage` the pages use. */
export interface BrowserStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
  /** Every key there is now. */
  keys(): readonly string[];
}

export interface OpenedStore {
  readonly store: BrowserStore;
  /** Nothing written now will be there next time. */
  readonly blocked: boolean;
}

const PROBE = "ontheclock.probe";

function saves(storage: Storage): boolean {
  try {
    storage.setItem(PROBE, "1");
    storage.removeItem(PROBE);
    return true;
  } catch {
    return false;
  }
}

/** `open` reads the browser's storage: it may throw, or answer `null`. */
export function openStore(open: () => Storage | null): OpenedStore {
  let real: Storage | null = null;
  try {
    real = open();
  } catch {
    // Blocked: everything is kept in memory.
  }
  const blocked = real === null || !saves(real);
  /** What the browser would not take (`null`: removed). */
  const held = new Map<string, string | null>();
  const store: BrowserStore = {
    getItem(key) {
      const mine = held.get(key);
      if (mine !== undefined) return mine;
      try {
        return real?.getItem(key) ?? null;
      } catch {
        return null;
      }
    },
    setItem(key, value) {
      try {
        if (real !== null) {
          real.setItem(key, value);
          held.delete(key);
          return;
        }
      } catch {
        // Full or refused: memory holds it.
      }
      held.set(key, value);
    },
    removeItem(key) {
      held.delete(key);
      try {
        real?.removeItem(key);
      } catch {
        held.set(key, null); // still there underneath: don't read it again
      }
    },
    keys() {
      let kept: string[] = [];
      try {
        if (real !== null) kept = Object.keys(real);
      } catch {
        // Blocked: only what memory holds.
      }
      const written = [...held].flatMap(([key, value]) => (value === null ? [] : [key]));
      return [...new Set([...kept.filter((key) => held.get(key) !== null), ...written])];
    },
  };
  return { store, blocked };
}

let opened: OpenedStore | null = null;

/** The page's one store. */
export function browserStore(): BrowserStore {
  opened ??= openStore(() => window.localStorage);
  return opened.store;
}

/** Whether `browserStore()` found the browser not saving (false before it is asked, and while
 * the build draws the first screens, where there is no browser). */
export function storageBlocked(): boolean {
  return typeof window !== "undefined" && opened?.blocked === true;
}
