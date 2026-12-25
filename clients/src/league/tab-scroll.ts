/** Where the page is scrolled to when the League page changes tab (issue #1448): a tapped
 * tab starts at its own top, under the stuck tab row; Back goes to where the person was. */

/** The wrapper of the tab row that stays at the top of a phone's screen. */
export const STICK = ".otl-stick";

/** How long a page may still be growing toward the wanted place. */
export const SCROLL_WAIT_MS = 10_000;

const TOUCHED = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

/** Scroll to `y` once the next view is drawn, and again whenever its answer changes the page's
 * height: reaching `y` ends nothing, since the short loading view is often tall enough. Ends
 * as soon as the person touches the page, and after `SCROLL_WAIT_MS`. Until then the browser
 * doesn't move the page itself to keep what it showed in place (scroll anchoring). Returns
 * how to stop; stop one before the next is started. */
export function scrollWhenTall(y: number): () => void {
  let stopped = false;
  let watcher: ResizeObserver | null = null;
  const page = document.documentElement;
  page.style.setProperty("overflow-anchor", "none");
  const stop = (): void => {
    if (stopped) return;
    stopped = true;
    page.style.removeProperty("overflow-anchor");
    watcher?.disconnect();
    clearTimeout(timer);
    for (const type of TOUCHED) globalThis.removeEventListener(type, stop);
  };
  const timer = setTimeout(stop, SCROLL_WAIT_MS);
  const go = (): void => {
    if (!stopped) globalThis.scrollTo?.(0, y);
  };
  // Not before the frame: the view is drawn after the tap or Back that asked for it.
  requestAnimationFrame(() => {
    if (stopped) return;
    for (const type of TOUCHED) globalThis.addEventListener(type, stop, { passive: true });
    go();
    if (typeof ResizeObserver === "undefined") return;
    watcher = new ResizeObserver(go);
    // The body stays as tall as the screen; what holds the page is what grows.
    watcher.observe(document.getElementById("app") ?? document.body);
  });
  return stop;
}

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
