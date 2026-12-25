/** Until when an answer kept on this device may be shown: the end of its week of games. */

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;
/** A Tuesday at 3 AM Eastern (standard time), when one week of games is over. */
const A_TUESDAY = Date.UTC(2026, 0, 6, 8);

const weekOf = (at: number): number => Math.floor((at - A_TUESDAY) / WEEK_MS);

/** Whether two moments are in the same week of games. */
export function sameGameWeek(a: number, b: number): boolean {
  return weekOf(a) === weekOf(b);
}
