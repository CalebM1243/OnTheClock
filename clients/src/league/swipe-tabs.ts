/**
 * The League page under a thumb: a sideways drag carries the open tab along and lets go
 * into the tab beside it, and a tab that opens comes in from the side it lies on. Only on a
 * touch screen, only what lies under the tab row moves, and only `translate` and `opacity`
 * change, written straight onto the elements: a drag draws nothing again.
 *
 * What a drag never takes: a touch that starts at the screen's edge (the phone's own Back),
 * inside something that scrolls sideways, in a field, or over an open sheet; a second
 * finger; and a move that is more down than across (the page scrolls, as before).
 */

/** What moves: everything under the stuck tab row but the page's foot and the bottom bar. */
const STILL = "footer, dialog, .ot-bar, .ot-sitefoot, .otl-pull, .otl-leaving";
/** A touch that starts in one of these is theirs. */
const THEIRS =
  'input:not([type="checkbox"], [type="radio"], [type="button"], [type="submit"]), textarea, select, dialog, [data-noswipe], .otl-sheet';
/** A bar stuck to the foot of the screen would leave its place when its parent moves. */
const PINNED = ".otl-go, .otl-picking, .otl-whatsnew";

/** This near the screen's side a drag is the phone's own (Back, the app switcher). */
export const EDGE_PX = 24;
/** A finger has to move this far before the drag is taken for sideways or not. */
export const SLOP_PX = 10;
/** Let go past this part of the width, and the next tab opens. */
export const COMMIT_PART = 0.28;
/** A flick this fast (px a ms) opens it after a short drag too. */
export const FLICK = 0.45;
const FLICK_MIN_PX = 28;
/** With no tab on that side the page follows at a fifth, so the end can be felt. */
const END_PULL = 0.2;
/** A tapped tab comes in over this distance; a dragged one from where it was let go. */
export const TAP_SLIDE_PX = 28;
const IN = { duration: 240, easing: "cubic-bezier(.2,.8,.2,1)" } as const;
const BACK = { duration: 180, easing: "cubic-bezier(.2,.8,.2,1)" } as const;

export interface SwipeTabs {
  /** The tab beside the open one: -1 the one before, 1 the one after; null for none, or
   * when nothing may move now (both lineups over the page, all leagues). */
  readonly beside: (step: -1 | 1) => string | null;
  readonly go: (id: string) => void;
}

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

/** Whether something between the touched element and the frame scrolls sideways. */
function scrollsAcross(from: Element, frame: HTMLElement): boolean {
  for (let el: Element | null = from; el !== null && el !== frame; el = el.parentElement) {
    if (el.scrollWidth > el.clientWidth + 1) {
      const flow = getComputedStyle(el).overflowX;
      if (flow === "auto" || flow === "scroll") return true;
    }
  }
  return false;
}

/** Whether a bar is stuck to the foot of the screen now. */
function pinned(frame: HTMLElement): boolean {
  for (const bar of frame.querySelectorAll(PINNED)) {
    if (getComputedStyle(bar).position === "fixed") return true;
  }
  return false;
}

function mayStart(touch: Touch, target: EventTarget | null, frame: HTMLElement): boolean {
  const width = globalThis.innerWidth;
  if (touch.clientX < EDGE_PX || touch.clientX > width - EDGE_PX) return false;
  if (!(target instanceof Element) || !frame.contains(target)) return false;
  if (target.closest(THEIRS) !== null || pinned(frame)) return false;
  if (document.querySelector("dialog[open]") !== null) return false;
  return !scrollsAcross(target, frame);
}

function place(els: readonly HTMLElement[], dx: number, width: number): void {
  const faded = String(1 - Math.min(Math.abs(dx) / width, 1) * 0.6);
  for (const el of els) {
    el.style.translate = `${dx}px 0`;
    el.style.opacity = faded;
  }
}

function clear(els: readonly HTMLElement[]): void {
  for (const el of els) {
    el.style.translate = "";
    el.style.opacity = "";
  }
}

/** The elements settle back from where they are (`fromPx`, with its fade). */
function settle(els: readonly HTMLElement[], fromPx: number, width: number): void {
  const faded = 1 - Math.min(Math.abs(fromPx) / width, 1) * 0.6;
  clear(els);
  if (lessMotion()) return;
  for (const el of els) {
    el.animate?.([{ translate: `${fromPx}px 0`, opacity: faded }, {}], BACK);
  }
}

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

/**
 * What was dragged aside goes on out of the screen while the next tab comes in beside it: a
 * picture of it (copies, not the elements, which the next tab takes over), held where each
 * part was let go and removed when it has left. Parts outside the screen are left out.
 */
export function leave(frame: HTMLElement, els: readonly HTMLElement[], byPx: number): void {
  if (lessMotion()) return;
  const picture = document.createElement("div");
  picture.className = "otl-leaving";
  picture.setAttribute("aria-hidden", "true");
  picture.inert = true;
  for (const el of els) {
    const box = el.getBoundingClientRect();
    if (box.bottom < 0 || box.top > globalThis.innerHeight || box.height === 0) continue;
    const copy = el.cloneNode(true) as HTMLElement;
    for (const named of [copy, ...copy.querySelectorAll("[id]")]) named.removeAttribute("id");
    Object.assign(copy.style, {
      position: "fixed",
      left: `${box.left}px`,
      top: `${box.top}px`,
      width: `${box.width}px`,
      height: `${box.height}px`,
      margin: "0",
      translate: "",
    });
    picture.append(copy);
  }
  const gone = (): void => picture.remove();
  frame.append(picture);
  const going = picture.animate?.([{}, { translate: `${byPx}px 0`, opacity: 0 }], IN);
  if (going === undefined) return void gone();
  going.addEventListener("finish", gone);
  going.addEventListener("cancel", gone);
  // A hidden page never finishes an animation: the picture must not outlive it.
  setTimeout(gone, IN.duration * 3);
}

interface Drag {
  readonly x: number;
  readonly y: number;
  readonly at: number;
  taken: boolean | null;
  dx: number;
  /** The last two places, for how fast the finger was when it let go. */
  lastX: number;
  lastAt: number;
  speed: number;
  els: readonly HTMLElement[];
}

/** How far the page follows a finger `dx` from where it started. */
function follow(dx: number, tabs: SwipeTabs): number {
  return tabs.beside(dx < 0 ? 1 : -1) === null ? dx * END_PULL : dx;
}

/** Whether letting go here opens the tab beside. */
export function commits(dx: number, speed: number, width: number): boolean {
  if (Math.abs(dx) >= width * COMMIT_PART) return true;
  return (
    Math.abs(dx) >= FLICK_MIN_PX && Math.abs(speed) >= FLICK && Math.sign(speed) === Math.sign(dx)
  );
}

/** How far away a tab opened by a drag starts: what was left of the way. */
let enterFrom: number | null = null;
/** For the next `slideIn` after a drag; null after a tap. Read once. */
export function takeEnterFrom(): number | null {
  const from = enterFrom;
  enterFrom = null;
  return from;
}

/** Listens for sideways drags on `frame` until the returned function is called. */
export function swipeTabs(frame: HTMLElement, tabs: SwipeTabs): () => void {
  let drag: Drag | null = null;

  const start = (event: TouchEvent): void => {
    const touch = event.touches[0];
    if (event.touches.length !== 1 || touch === undefined) return void cancel();
    if (!mayStart(touch, event.target, frame)) return;
    if (tabs.beside(1) === null && tabs.beside(-1) === null) return;
    const at = event.timeStamp;
    const x = touch.clientX;
    drag = { x, y: touch.clientY, at, taken: null, dx: 0, lastX: x, lastAt: at, speed: 0, els: [] };
  };

  const move = (event: TouchEvent): void => {
    const touch = event.touches[0];
    if (drag === null || touch === undefined || drag.taken === false) return;
    const dx = touch.clientX - drag.x;
    const dy = touch.clientY - drag.y;
    if (drag.taken === null) {
      if (Math.hypot(dx, dy) < SLOP_PX) return;
      drag.taken = Math.abs(dx) > Math.abs(dy) * 1.3;
      if (!drag.taken) return;
      drag.els = movers(frame);
      frame.setAttribute("data-dragging", "");
    }
    if (event.cancelable) event.preventDefault();
    const dt = event.timeStamp - drag.lastAt;
    if (dt > 0) drag.speed = (touch.clientX - drag.lastX) / dt;
    drag.lastX = touch.clientX;
    drag.lastAt = event.timeStamp;
    drag.dx = dx;
    if (!lessMotion()) place(drag.els, follow(dx, tabs), globalThis.innerWidth);
  };

  const end = (): void => {
    const was = drag;
    drag = null;
    if (was === null || was.taken !== true) return;
    frame.removeAttribute("data-dragging");
    const width = globalThis.innerWidth;
    const next = tabs.beside(was.dx < 0 ? 1 : -1);
    if (next === null || !commits(was.dx, was.speed, width)) {
      return void settle(was.els, follow(was.dx, tabs), width);
    }
    const left = Math.max(TAP_SLIDE_PX, width - Math.abs(was.dx));
    leave(frame, was.els, Math.sign(was.dx) * left);
    clear(was.els);
    enterFrom = left;
    navigator.vibrate?.(8);
    tabs.go(next);
  };

  function cancel(): void {
    const was = drag;
    drag = null;
    if (was?.taken !== true) return;
    frame.removeAttribute("data-dragging");
    settle(was.els, follow(was.dx, tabs), globalThis.innerWidth);
  }

  frame.addEventListener("touchstart", start, { passive: true });
  frame.addEventListener("touchmove", move, { passive: false });
  frame.addEventListener("touchend", end);
  frame.addEventListener("touchcancel", cancel);
  return () => {
    cancel();
    frame.removeEventListener("touchstart", start);
    frame.removeEventListener("touchmove", move);
    frame.removeEventListener("touchend", end);
    frame.removeEventListener("touchcancel", cancel);
  };
}
