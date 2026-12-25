/**
 * Your place on a page, for when you come back to it: from another page with Back, or with a
 * reload. A phone often keeps the whole page and nothing needs doing. When it has let go of
 * it, the page starts again, short, and the browser's own restoring lands at its bottom: the
 * answers then push the foot down and the browser holds on to the foot. So the place is noted
 * on the history entry as the page is left, and gone to once the page is tall enough.
 */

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

const PLACE = "ontheclock-place";

function noted(state: unknown): number {
  const y: unknown = typeof state === "object" && state !== null ? Reflect.get(state, PLACE) : 0;
  return typeof y === "number" && y > 0 ? y : 0;
}

/** What `history.replaceState` says as a page is reloaded is lost in Chrome (that the browser
 * should not scroll is not), so for a reload the place is in this tab's own storage too, with the page it belongs to: a page
 * that ends without a word (a crash) must not take the place of the one before it. */
const RELOAD = "ontheclock.place";

function keepForReload(y: number): void {
  try {
    sessionStorage.setItem(RELOAD, `${y} ${location.pathname}`);
  } catch {
    // Blocked: a reload starts at the top.
  }
}

/** Whether this page was loaded again, rather than opened or come back to. */
export function wasReloaded(): boolean {
  const [opened] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  return opened?.type === "reload";
}

/** The place this page had when it was reloaded; `null` when it was opened another way. */
function reloadedAt(): number | null {
  try {
    const kept = wasReloaded() ? sessionStorage.getItem(RELOAD) : null;
    const [y, page] = kept?.split(" ") ?? [];
    return page === location.pathname && Number(y) >= 0 ? Number(y) : null;
  } catch {
    return null;
  }
}

/** Where the page was when it was left. */
export function placeBefore(): number {
  return typeof history === "undefined" ? 0 : (reloadedAt() ?? noted(history.state));
}

/** Read as the page's code arrives: a page may write its own state over it as it starts. */
const before = placeBefore();

/** Goes to the place noted when this page was left (`from`), and notes it when it is left
 * again. Called once, as the page is put in (site/mount.ts). */
export function keepPlace(from: number = before): void {
  if (typeof history === "undefined") return;
  let usual = history.scrollRestoration;
  if (from > 0) {
    history.scrollRestoration = "manual";
    scrollWhenTall(from);
  }
  addEventListener("pagehide", () => {
    const state: unknown = history.state;
    usual = history.scrollRestoration;
    history.scrollRestoration = "manual";
    history.replaceState({ ...(typeof state === "object" ? state : null), [PLACE]: scrollY }, "");
    keepForReload(scrollY);
  });
  addEventListener("pageshow", (event) => {
    if (event.persisted) history.scrollRestoration = usual;
  });
}
