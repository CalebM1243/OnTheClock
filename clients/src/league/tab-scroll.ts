/** Where the page is scrolled to when the League page changes tab (issue #1448): a tapped
 * tab starts at its own top, under the stuck tab row; Back goes to where the person was. */

import { scrollWhenTall } from "../site/place";

export { SCROLL_WAIT_MS, scrollWhenTall } from "../site/place";

/** The wrapper of the tab row that stays at the top of a phone's screen. */
export const STICK = ".otl-stick";

/** The scroll position at which the stuck row just meets the top of the screen. */
function stickAt(row: HTMLElement): number {
  const inset = parseFloat(getComputedStyle(row).top) || 0;
  // A stuck box reports where it is stuck, so it is measured where it would lie.
  row.style.position = "static";
  const top = row.getBoundingClientRect().top + globalThis.scrollY;
  row.style.position = "";
  return Math.max(0, Math.round(top - inset));
}

/** With the row stuck, a tapped tab starts right under it. Before that the header and
 * title are on the screen and nothing moves. */
export function toTabTop(frame: HTMLElement | null): (() => void) | null {
  const row = frame?.querySelector<HTMLElement>(`${STICK}[data-stuck]`);
  return row ? scrollWhenTall(stickAt(row)) : null;
}
