/**
 * Pull down at the top of the League page to read it again, as in an app from the store: a
 * round mark comes down with the finger, fills as it nears the point of no return, turns
 * while the answers are read and says when they are in. An app on an iPhone's Home Screen
 * has no reload button, so this is its only one. Touch screens only; the mark is one element
 * on the body, moved with `translate` alone.
 */
import { SLOP_PX } from "./swipe-tabs";
import { lessMotion } from "./tab-slide";

/** The mark follows the finger at half its speed and stops here. */
const MAX_PX = 96;
/** Let go with the mark this far down, and the page reads again. */
export const ARMED_PX = 64;
/** The mark turns at least this long, so a fast answer is still seen to have been asked. */
export const SHOWN_MS = 500;
/** However slow the answers, the mark leaves after this. */
export const GIVE_UP_MS = 10_000;
const DONE_MS = 450;
const RING = 2 * Math.PI * 9;
const SVG = "http://www.w3.org/2000/svg";

function svg(name: string, attributes: Record<string, string>): SVGElement {
  const el = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
  return el;
}

interface Mark {
  readonly box: HTMLElement;
  readonly ring: SVGElement;
  readonly words: HTMLElement;
}

function makeMark(): Mark {
  const box = document.createElement("div");
  box.className = "otl-pull";
  box.setAttribute("role", "status");
  const picture = svg("svg", { viewBox: "0 0 24 24", width: "24", height: "24" });
  picture.setAttribute("aria-hidden", "true");
  const ring = svg("circle", { cx: "12", cy: "12", r: "9", class: "otl-pull-ring" });
  ring.style.strokeDasharray = String(RING);
  const tick = svg("path", { d: "M7.5 12.5l3 3 6-6.5", class: "otl-pull-tick" });
  picture.append(ring, tick);
  const words = document.createElement("span");
  words.className = "ot-sr";
  box.append(picture, words);
  document.body.append(box);
  return { box, ring, words };
}

function show(mark: Mark, px: number): void {
  mark.box.style.translate = `0 ${px}px`;
  mark.box.style.opacity = String(Math.min(1, px / 24));
  mark.ring.style.strokeDashoffset = String(RING * (1 - Math.min(1, px / ARMED_PX) * 0.85));
  mark.ring.style.rotate = `${px * 2.4}deg`;
}

const wait = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

/** The mark, made when it is first needed: where to put it, how it leaves, and its end. */
function marker() {
  let mark: Mark | null = null;
  /** Counts what the mark was last told: a late "gone" must not hide a new pull. */
  let told = 0;
  const put = (px: number, state: string, words = ""): void => {
    told += 1;
    mark ??= makeMark();
    mark.box.setAttribute("data-state", state);
    mark.words.textContent = words;
    show(mark, px);
  };
  const away = (): void => {
    if (mark === null) return;
    const { box, words } = mark;
    told += 1;
    const mine = told;
    const gone = (): void => {
      if (mine !== told) return;
      box.style.translate = "";
      box.style.opacity = "0";
      box.removeAttribute("data-state");
      words.textContent = "";
    };
    if (lessMotion() || box.animate === undefined) return void gone();
    const leaving = box.animate([{}, { translate: "0 0", opacity: 0 }], {
      duration: 180,
      easing: "ease-in",
    });
    leaving.addEventListener("finish", gone);
    leaving.addEventListener("cancel", gone);
    // A hidden page never finishes an animation: the mark must not stay.
    setTimeout(gone, 400);
  };
  return { put, away, remove: () => mark?.box.remove() };
}

/**
 * Listens for pulls on `frame` until the returned function is called. `refresh` reads the
 * page again and settles when it has; it never throws.
 */
export function pullToRefresh(frame: HTMLElement, refresh: () => Promise<unknown>): () => void {
  const { put, away, remove } = marker();
  let from: { readonly x: number; readonly y: number; taken: boolean | null; px: number } | null =
    null;
  let busy = false;
  let live = true;

  const read = async (): Promise<void> => {
    busy = true;
    put(ARMED_PX, "reading", "Reading again");
    await Promise.race([Promise.all([refresh(), wait(SHOWN_MS)]), wait(GIVE_UP_MS)]);
    if (!live) return;
    put(ARMED_PX, "done", "Reading again");
    await wait(DONE_MS);
    busy = false;
    if (live) away();
  };

  const start = (event: TouchEvent): void => {
    const touch = event.touches[0];
    from = null;
    if (busy || event.touches.length !== 1 || touch === undefined) return;
    if (globalThis.scrollY > 0 || document.querySelector("dialog[open]") !== null) return;
    from = { x: touch.clientX, y: touch.clientY, taken: null, px: 0 };
  };

  const move = (event: TouchEvent): void => {
    const touch = event.touches[0];
    if (from === null || touch === undefined || from.taken === false) return;
    const dx = touch.clientX - from.x;
    const dy = touch.clientY - from.y;
    if (from.taken === null) {
      if (Math.hypot(dx, dy) < SLOP_PX) return;
      from.taken = dy > Math.abs(dx) * 1.3 && globalThis.scrollY <= 0;
      if (!from.taken) return;
    }
    const px = Math.max(0, Math.min(MAX_PX, dy * 0.5));
    if (px >= ARMED_PX && from.px < ARMED_PX) navigator.vibrate?.(8);
    from.px = px;
    put(px, px >= ARMED_PX ? "armed" : "pulling");
  };

  const end = (): void => {
    const was = from;
    from = null;
    if (was?.taken !== true) return;
    if (was.px >= ARMED_PX) void read();
    else away();
  };

  frame.addEventListener("touchstart", start, { passive: true });
  frame.addEventListener("touchmove", move, { passive: true });
  frame.addEventListener("touchend", end);
  frame.addEventListener("touchcancel", end);
  return () => {
    live = false;
    frame.removeEventListener("touchstart", start);
    frame.removeEventListener("touchmove", move);
    frame.removeEventListener("touchend", end);
    frame.removeEventListener("touchcancel", end);
    remove();
  };
}
