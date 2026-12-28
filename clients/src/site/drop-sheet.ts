/** Forgetting the kept cheat sheet, apart from the rest of kept-sheet-store.ts: signing out
 * needs only this, and every page can sign out. */

/** The cache sw.js and offline.js name too (tests/offline.test.ts holds them together). Its
 * name must not start with the "No signal" screen's prefix, or a new worker would delete the
 * sheet. */
export const SHEET_CACHE = "otc-sheet-v1";

export type Caches = Pick<CacheStorage, "open" | "delete" | "keys">;

export const ours = (): Caches | undefined => (typeof caches === "undefined" ? undefined : caches);

/** Forget it: "Remove", signing out, another person's key, a deleted account. */
export async function dropKeptSheet(store = ours()): Promise<void> {
  try {
    await store?.delete(SHEET_CACHE);
  } catch {
    // Blocked storage kept nothing.
  }
}
