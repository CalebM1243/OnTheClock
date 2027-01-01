/** On the page while the last thing done was a tap or a click, not a key. */
export const TOUCHED = "data-touched";

/** Safari on a phone shows a pressed look (`:active`) only on a page that listens for
 * touches; with its own grey box turned off (site/base.ts) a tap would show nothing. */
export function showPresses(): void {
  addEventListener("touchstart", () => undefined, { passive: true });
  followFocus();
}

/** Safari gives a tapped button no focus, so when the page moves the focus next (into a sheet,
 * and back to the row that opened it) it takes that for the keyboard's and draws the ring.
 * The ring waits for a key: the styles (site/tokens.ts) leave it out on a touched page. */
function followFocus(): void {
  const root = document.documentElement;
  const options = { capture: true, passive: true };
  addEventListener("pointerdown", () => root.setAttribute(TOUCHED, ""), options);
  addEventListener("keydown", () => root.removeAttribute(TOUCHED), options);
}
