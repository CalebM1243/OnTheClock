/** Safari on a phone shows a pressed look (`:active`) only on a page that listens for
 * touches; with its own grey box turned off (site/base.ts) a tap would show nothing. */
export function showPresses(): void {
  addEventListener("touchstart", () => undefined, { passive: true });
}
