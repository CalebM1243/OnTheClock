/**
 * A League tab that opens comes in from the side it lies on in the tab row, whatever opened
 * it: a tap, Back, or a drag (swipe-tabs.ts, loaded on touch screens only). Only `translate`
 * and `opacity` move, on what lies under the tab row.
 */

/** What moves: everything under the stuck tab row but the page's foot and the bottom bar. */
const STILL = "footer, dialog, .ot-bar, .ot-sitefoot, .otl-pull, .otl-leaving";
/** `matchMedia` is missing where a page is prepared. */
export const lessMotion = (): boolean =>
  globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** The boxes among `els`: a wrapper without a box of its own gives its children's. */
function boxes(els: Iterable<Element>, into: HTMLElement[] = []): HTMLElement[] {
  for (const el of els) {
    if (!(el instanceof HTMLElement) || el.matches(STILL)) continue;
    const shown = getComputedStyle(el).display;
    if (shown === "contents") boxes(el.children, into);
    else if (shown !== "none") into.push(el);
  }
  return into;
}

/** The elements that follow the finger. */
export function movers(frame: HTMLElement): HTMLElement[] {
  const row = frame.querySelector(":scope > .otl-stick");
  if (row === null) return [];
  const after: Element[] = [];
  for (let el = row.nextElementSibling; el !== null; el = el.nextElementSibling) after.push(el);
  return boxes(after);
}

/** A tapped tab comes in over this distance; a dragged one from where it was let go. */
export const TAP_SLIDE_PX = 28;
export const IN = { duration: 240, easing: "cubic-bezier(.2,.8,.2,1)" } as const;
/** A tab whose code or answer is still on its way draws a moment later: what arrives within
 * this long comes in the same way. */
export const LATE_MS = 400;

/**
 * The tab just opened comes in from its side: `step` 1 from the right (it lies after the one
 * that was open), -1 from the left. `fromPx`: how far away it starts. Returns how to stop
 * waiting for parts that draw late.
 */
export function slideIn(
  frame: HTMLElement,
  step: -1 | 1,
  fromPx: number = TAP_SLIDE_PX,
): () => void {
  if (lessMotion()) return () => undefined;
  const came = new Set<HTMLElement>();
  const bring = (px: number): void => {
    for (const el of movers(frame)) {
      if (came.has(el)) continue;
      came.add(el);
      el.animate?.([{ translate: `${step * px}px 0`, opacity: 0 }, {}], IN);
    }
  };
  bring(fromPx);
  if (typeof MutationObserver === "undefined") return () => undefined;
  const late = new MutationObserver(() => bring(TAP_SLIDE_PX));
  late.observe(frame, { childList: true });
  for (const el of frame.children) {
    if (getComputedStyle(el).display === "contents") late.observe(el, { childList: true });
  }
  const stop = (): void => {
    late.disconnect();
    clearTimeout(timer);
  };
  const timer = setTimeout(stop, LATE_MS);
  return stop;
}

/** How far away a tab opened by a drag starts: what was left of the way. */
let enterFrom: number | null = null;
export function setEnterFrom(px: number): void {
  enterFrom = px;
}
/** For the next `slideIn` after a drag; null after a tap. Read once. */
export function takeEnterFrom(): number | null {
  const from = enterFrom;
  enterFrom = null;
  return from;
}
