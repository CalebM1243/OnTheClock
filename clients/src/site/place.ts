/**
 * Your place on a page, for when you come back to it: from another page with Back, or with a
 * reload. A phone often keeps the whole page and nothing needs doing. When it has let go of
 * it, the page starts again, short, and the browser's own restoring lands at its bottom: the
 * answers then push the foot down and the browser holds on to the foot. So the place is noted
 * on the history entry while the page is read, and gone to once the page is tall enough.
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

/** Where a history entry holds it. */
export const PLACE = "ontheclock-place";

/** The place a history entry holds; `undefined` when none was ever noted on it. */
export function placeIn(state: unknown): number | undefined {
  if (typeof state !== "object" || state === null) return undefined;
  const y: unknown = Reflect.get(state, PLACE);
  return typeof y === "number" ? Math.max(0, y) : undefined;
}

/** For a reload the place is in this tab's own storage too, to the last moment, with the page
 * it belongs to: a page that ends without a word (a crash) must not take the place of the one
 * before it. */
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
  return typeof history === "undefined" ? 0 : (reloadedAt() ?? placeIn(history.state) ?? 0);
}

/** Read as the page's code arrives: a page may write its own state over it as it starts. */
const before = placeBefore();

/** Where the page stood at its last scroll. Asking the browser as the page is left makes it
 * lay the whole page out once more (a fade to the next page has just unsettled it): a fifth
 * of a second on a long list, half a second on a slow phone, before the next page may start.
 * Every move of the page is a scroll, so what was seen last is where it stands. */
let lastSeen = 0;

/** How long the page must have stood still before its place is noted. */
const STILL_MS = 150;

/** Notes the place on the history entry once a scroll has ended, and at each tap (it may be
 * on a link). Never as the page is left: by then Safari's current entry can be the one being
 * gone back to, whose own note, and the League tab it holds, would be written over. */
function noteWhileRead(): void {
  const note = (): void => {
    const state: unknown = history.state;
    if ((placeIn(state) ?? 0) === Math.max(0, scrollY)) return;
    history.replaceState({ ...(typeof state === "object" ? state : null), [PLACE]: scrollY }, "");
  };
  let still: ReturnType<typeof setTimeout> | undefined;
  const wait = (): void => {
    lastSeen = scrollY;
    clearTimeout(still);
    still = setTimeout(note, STILL_MS);
  };
  addEventListener("scroll", wait, { passive: true });
  addEventListener("click", note, true);
  // A scroll that had not ended belongs to the entry just left.
  for (const left of ["popstate", "pagehide"]) addEventListener(left, () => clearTimeout(still));
}

/** Goes to the place noted when this page was left (`from`), and notes it when it is left
 * again. Called once, as the page is put in (site/mount.ts). */
export function keepPlace(from: number = before): void {
  if (typeof history === "undefined") return;
  let usual = history.scrollRestoration;
  if (from > 0) {
    history.scrollRestoration = "manual";
    scrollWhenTall(from);
  }
  // A page the browser brought back with its place (a kept page, a reload) says so by a
  // scroll; until then this is where it stands.
  lastSeen = Math.max(0, globalThis.scrollY ?? 0);
  noteWhileRead();
  addEventListener("pagehide", () => {
    usual = history.scrollRestoration;
    history.scrollRestoration = "manual";
    keepForReload(lastSeen);
  });
  addEventListener("pageshow", (event) => {
    if (event.persisted) history.scrollRestoration = usual;
  });
}
