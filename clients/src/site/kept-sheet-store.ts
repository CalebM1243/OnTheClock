/** Where the kept cheat sheet lies (#1985): its own cache, one address, one sheet. sw.js
 * answers that address from here and offline.js reads when it was made; both write the same
 * names out (tests/offline.test.ts holds them together). Its name must not start with the
 * "No signal" screen's prefix, or a new worker would delete the sheet. */
export const SHEET_CACHE = "otc-sheet-v1";
export const SHEET_PATH = "/app/kept-sheet.html";
export const MADE_HEADER = "x-otc-made";

export type Caches = Pick<CacheStorage, "open" | "delete" | "keys">;

const ours = (): Caches | undefined => (typeof caches === "undefined" ? undefined : caches);

/** Keep this page in place of any kept before. Throws when the browser won't. */
export async function keepSheet(html: string, at: Date, store = ours()): Promise<void> {
  if (store === undefined) throw new Error("no cache here");
  const cache = await store.open(SHEET_CACHE);
  await cache.put(
    SHEET_PATH,
    new Response(html, {
      headers: { "Content-Type": "text/html; charset=utf-8", [MADE_HEADER]: at.toISOString() },
    }),
  );
}

/** When the kept sheet was made; null with none kept. */
export async function keptSheetMade(store = ours()): Promise<Date | null> {
  try {
    const cache = await store?.open(SHEET_CACHE);
    const made = (await cache?.match(SHEET_PATH))?.headers.get(MADE_HEADER);
    const at = new Date(made ?? "");
    return Number.isNaN(at.getTime()) ? null : at;
  } catch {
    return null;
  }
}

/** Forget it: "Remove", signing out, another person's key, a deleted account. */
export async function dropKeptSheet(store = ours()): Promise<void> {
  try {
    await store?.delete(SHEET_CACHE);
  } catch {
    // Blocked storage kept nothing.
  }
}
