/**
 * The few movements that show what just changed. They run only on a change (never when a
 * page opens), last a fifth of a second, and touch nothing but opacity and transform (a list
 * is also cut at its edges while its rows slide), so nothing on the page is laid out again.
 * A device that asks for less motion gets none: the change is on the screen either way.
 */
import type { RefObject } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";

import { panelWindow } from "../core/panel-window";

const QUICK = { duration: 200, easing: "ease-out" } as const;

/** New words in a place that stays: they rise into it. */
export const RISE: Keyframe[] = [{ opacity: 0.35, transform: "translateY(5px)" }, {}];
/** Something that was put in its place: it settles. */
export const SETTLE: Keyframe[] = [{ opacity: 0.4, transform: "scale(0.8)" }, {}];
/** One beat, for a number that wants a look: a new price, the clock's last seconds. */
export const BEAT: Keyframe[] = [{ transform: "scale(1.08)" }, {}];

function move(element: Element | null, frames: Keyframe[]): void {
  // `animate` is missing where the tests run, and `matchMedia` where a page is prepared.
  if (globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  element?.animate?.(frames, QUICK);
}

/** Plays `frames` on the element each time `value` changes; `null` frames, nothing. */
export function useMove<T extends Element>(
  value: unknown,
  frames: Keyframe[] | null,
): RefObject<T | null> {
  const element = useRef<T>(null);
  const was = useRef(value);
  useLayoutEffect(() => {
    if (was.current === value) return;
    was.current = value;
    if (frames !== null) move(element.current, frames);
  }, [value]);
  return element;
}

/** Plays `frames` once, as the element arrives. */
export function useArrive<T extends Element>(frames: Keyframe[]): RefObject<T | null> {
  const element = useRef<T>(null);
  useLayoutEffect(() => move(element.current, frames), []);
  return element;
}

/** Where a list and what stands around it are, each measured from the top of its own
 * parent, so that a thing carried along with its parent has not moved. */
interface Places {
  readonly tops: Map<Element, number>;
  /** How tall the lists, and the cards they stand in, are. */
  readonly heights: Map<Element, number>;
}

function measure({ tops, heights }: Places, els: Iterable<Element>): void {
  for (const el of els) {
    const { top, height } = el.getBoundingClientRect();
    // A button stuck to the foot of the screen stays there however long its card is.
    const stuck = getComputedStyle(el).position === "sticky";
    tops.set(el, stuck ? top : top - (el.parentElement?.getBoundingClientRect().top ?? 0));
    heights.set(el, height);
  }
}

/** The rows; with `whole`, also everything on the page that stands under their lists. */
function places(root: Element | null, whole: boolean): Places {
  const found: Places = { tops: new Map(), heights: new Map() };
  const rows = [...(root?.querySelectorAll("[data-row]") ?? [])];
  measure(found, rows);
  if (!whole) return found;
  for (const list of new Set(rows.map((row) => row.parentElement))) {
    for (let el = list; el !== null && el !== el.ownerDocument.body; el = el.parentElement) {
      if (found.heights.has(el)) break;
      measure(found, [el]);
      for (let next = el.nextElementSibling; next !== null; next = next.nextElementSibling)
        measure(found, [next]);
    }
  }
  return found;
}

const from = (by: number): Keyframe[] => [{ transform: `translateY(${by}px)` }, {}];

/** From the first row that changed place, the list moves as one block into where it now
 * stands, cut off at the list's own edges: so no two rows ever lie over each other. */
function slide(list: Element, was: ReadonlyMap<Element, number>, now: Map<Element, number>): void {
  const rows = [...now.keys()].filter((row) => row.parentElement === list);
  const shift = (row: Element): number => (was.get(row) ?? NaN) - (now.get(row) ?? NaN);
  const first = rows.findIndex((row) => !(Math.abs(shift(row)) < 1));
  const by = shift(rows.slice(first).find((row) => Math.abs(shift(row)) >= 1) ?? list);
  // Nobody stayed (another list), or so far that it would be a scroll: just show it.
  if (first < 0 || !(Math.abs(by) < panelWindow().innerHeight / 2)) return;
  // Down from under the list's own heading: the two would cross.
  if (by < 0 && (now.get(rows[0] ?? list) ?? 0) >= 1) return;
  move(list, [{ clipPath: "inset(0)" }, { clipPath: "inset(0)" }]);
  const at = list.getBoundingClientRect().top;
  for (const row of rows.slice(first)) {
    const top = at + (now.get(row) ?? 0);
    if (Math.min(top, top + by) < panelWindow().innerHeight) move(row, from(by));
  }
}

/** What stood under a row that went moves up with it: the rows, a button under the list, the
 * next card. A card that got shorter keeps its color under them until they are in. False
 * where that isn't what happened (something came, or too much changed). */
function close(was: Places): boolean {
  const now: Places = { tops: new Map(), heights: new Map() };
  measure(
    now,
    [...was.tops.keys()].filter((el) => el.isConnected),
  );
  const up = [...now.tops].map(([el, top]) => [el, (was.tops.get(el) ?? top) - top] as const);
  if (up.some(([, by]) => by < -1 || by > panelWindow().innerHeight / 2)) return false;
  // Gone from above the screen: the browser keeps in place what is being read.
  const first = Math.min(
    ...up.map(([el, by]) => (by >= 1 ? el.getBoundingClientRect().top : Infinity)),
  );
  if (first < 0) return true;
  // All is read before anything moves.
  const steps = up.flatMap(([el, by]): [Element, Keyframe[]][] => {
    if (el.getBoundingClientRect().top >= panelWindow().innerHeight) return [];
    const less = (was.heights.get(el) ?? 0) - (now.heights.get(el) ?? 0);
    const color = getComputedStyle(el).backgroundColor;
    const filled = less >= 1 && !/^$|, 0\)$|^transparent$/.test(color);
    return [
      ...(by >= 1 ? [[el, from(by)] as [Element, Keyframe[]]] : []),
      ...(filled
        ? [
            [el, [{ boxShadow: `0 ${less}px 0 ${color}` }, { boxShadow: `0 0 0 ${color}` }]] as [
              Element,
              Keyframe[],
            ],
          ]
        : []),
    ];
  });
  for (const [el, frames] of steps) move(el, frames);
  return true;
}

/** Lists whose rows come, go and change places: when `order` changes, the rows slide to
 * where they now stand, so the eye can follow. The rows are the elements inside marked
 * `data-row`, each kept by its key. A `null` order (the list is being searched, say) moves
 * nothing, in or out of it. With `whole`, the page under the list moves up with the rows. */
export function useSlide<T extends Element>(
  order: string | null,
  whole = false,
): RefObject<T | null> {
  const root = useRef<T>(null);
  const seen = useRef(order);
  const before = useRef<Places | null>(null);
  // Read while the old rows still stand: this render has not reached the page yet.
  if (seen.current !== order) {
    before.current = order === null || seen.current === null ? null : places(root.current, whole);
    seen.current = order;
  }
  useLayoutEffect(() => {
    const was = before.current;
    before.current = null;
    if (was === null || was.tops.size === 0) return;
    if (whole && close(was)) return;
    const now = places(root.current, false).tops;
    const lists = new Set([...now.keys()].map((row) => row.parentElement));
    for (const list of lists) if (list !== null) slide(list, was.tops, now);
  }, [order]);
  return root;
}
