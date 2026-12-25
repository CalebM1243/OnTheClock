/**
 * The few movements that show what just changed. They run only on a change (never when a
 * page opens), last a fifth of a second, and touch nothing but opacity and transform, so
 * nothing on the page is laid out again.
 * A device that asks for less motion gets none: the change is on the screen either way.
 */
import type { RefObject } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";

const QUICK = { duration: 200, easing: "ease-out" } as const;

/** New words in a place that stays: they rise into it. */
export const RISE: Keyframe[] = [{ opacity: 0.35, transform: "translateY(5px)" }, {}];
/** Something that was put in its place: it settles. */
export const SETTLE: Keyframe[] = [{ opacity: 0.4, transform: "scale(0.8)" }, {}];
/** One beat, for a number that wants a look: a new price. */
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
