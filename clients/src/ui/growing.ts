/**
 * A long list drawn in pieces: what fills the screen at once, the rest right after, a piece
 * at a time. On an older phone 300 player rows take over a second, and nothing on the page
 * answers a tap until they are in. Everything is in the page a moment later, so the
 * browser's own "find in page" and a screen reader still get the whole list.
 */
import { useEffect, useState } from "preact/hooks";

/** Rows drawn with the tap or answer that asked for the list: more than a tall screen holds. */
export const AT_ONCE = 40;
const PIECE = 60;

/** How many rows of `total` to draw now. `list` names the list: a new one starts over. */
export function useGrowing(list: string, total: number): number {
  const [grown, setGrown] = useState({ list, rows: AT_ONCE });
  const rows = grown.list === list ? grown.rows : AT_ONCE;
  useEffect(() => {
    if (rows >= total) return undefined;
    // After the paint, and after a tap that came in meanwhile.
    const timer = setTimeout(() => setGrown({ list, rows: rows + PIECE }), 0);
    return () => clearTimeout(timer);
  }, [list, rows, total]);
  return rows;
}
