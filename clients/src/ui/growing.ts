/**
 * A long list drawn in pieces: what fills the screen at once, the rest right after, a piece
 * at a time. On an older phone 300 player rows take over a second, and nothing on the page
 * answers a tap until they are in. Everything is in the page a moment later, so the
 * browser's own "find in page" and a screen reader still get the whole list.
 */
import { useEffect, useState } from "preact/hooks";

/** The most rows drawn with the tap or answer that asked for the list. */
export const AT_ONCE = 40;
/** Rows added at a time afterwards. A phone gets few, so it answers a tap in between; a
 * computer draws them faster than it lays the page out again, so it gets them in few goes. */
export const PIECE = 12;
export const WIDE_PIECE = 60;
const WIDE_PX = 760;
/** The lowest a row stands, and the rows drawn past the screen's foot. */
const ROW_PX = 64;
const SPARE_ROWS = 4;

/** Rows that fill a screen of this size and a little more: a phone holds a dozen, a wide
 * screen two or three columns of them. Drawing more than that first only delays the list. */
export function screenful(width: number, height: number): number {
  if (!(width > 0 && height > 0)) return AT_ONCE;
  const columns = width >= 1600 ? 3 : width >= 760 ? 2 : 1;
  const rows = (Math.ceil(height / ROW_PX) + SPARE_ROWS) * columns;
  return Math.min(AT_ONCE, rows);
}

/** The rows the next piece adds on a screen this wide. */
export function pieceFor(width: number): number {
  return width >= WIDE_PX ? WIDE_PIECE : PIECE;
}

/** Runs `work` when the page has nothing else to do (a tap, or the next page arriving, goes
 * first), and soon in any case; where the browser can't say when that is, right after the
 * paint. Returns how to call it off. */
export function whenIdle(
  work: () => void,
  page: IdleWindow | undefined = idleWindow(),
): () => void {
  if (page?.requestIdleCallback !== undefined && page.cancelIdleCallback !== undefined) {
    const id = page.requestIdleCallback(work, { timeout: IDLE_LIMIT_MS });
    return () => page.cancelIdleCallback?.(id);
  }
  const timer = setTimeout(work, 0);
  return () => clearTimeout(timer);
}

/** The longest a piece waits for a quiet moment. */
export const IDLE_LIMIT_MS = 300;

export interface IdleWindow {
  requestIdleCallback?: (work: () => void, options: { timeout: number }) => number;
  cancelIdleCallback?: (id: number) => void;
}

function idleWindow(): IdleWindow | undefined {
  return typeof window === "undefined" ? undefined : window;
}

function first(): number {
  return typeof window === "undefined" ? AT_ONCE : screenful(window.innerWidth, window.innerHeight);
}

/** How many rows of `total` to draw now. `list` names the list: a new one starts over. */
export function useGrowing(list: string, total: number): number {
  const [grown, setGrown] = useState(() => ({ list, rows: first() }));
  const rows = grown.list === list ? grown.rows : first();
  useEffect(() => {
    if (rows >= total) return undefined;
    // After the paint, and after a tap that came in meanwhile.
    const width = typeof window === "undefined" ? 0 : window.innerWidth;
    return whenIdle(() => setGrown({ list, rows: rows + pieceFor(width) }));
  }, [list, rows, total]);
  return rows;
}
