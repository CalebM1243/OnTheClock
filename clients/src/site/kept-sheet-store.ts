/** Where the kept cheat sheet lies (#1985): its own cache, one address, one sheet. sw.js
 * answers that address from here and offline.js reads when it was made; both write the same
 * names out (tests/offline.test.ts holds them together). */
import { ours, SHEET_CACHE } from "./drop-sheet";

export { dropKeptSheet, SHEET_CACHE, type Caches } from "./drop-sheet";
export const SHEET_PATH = "/app/kept-sheet.html";
export const MADE_HEADER = "x-otc-made";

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
