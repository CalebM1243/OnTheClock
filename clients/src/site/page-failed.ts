/** A block that says something didn't load tells the rest of the page, so the league's bar
 * above it doesn't say the same failure again, and its "Try again" asks for what the bar
 * couldn't read too (issue #2980). */
import { useEffect, useRef, useState } from "preact/hooks";

let shown = 0;
const watching = new Set<() => void>();
const besides = new Set<() => void>();

const told = (): void => watching.forEach((look) => look());

/** For the block itself: it is on the page while it is drawn. */
export function useShowsFailure(): void {
  useEffect(() => {
    shown += 1;
    told();
    return () => {
      shown -= 1;
      told();
    };
  }, []);
}

/** Whether such a block is on the page now. */
export function useFailureShown(): boolean {
  const [is, setIs] = useState(() => shown > 0);
  useEffect(() => {
    const look = (): void => setIs(shown > 0);
    watching.add(look);
    look();
    return () => void watching.delete(look);
  }, []);
  return is;
}

/** Ask for this too whenever a block's "Try again" is pressed; `undefined`: nothing to ask. */
export function useAskedBesides(again: (() => void) | undefined): void {
  const latest = useRef(again);
  latest.current = again;
  const wanted = again !== undefined;
  useEffect(() => {
    if (!wanted) return undefined;
    const run = (): void => latest.current?.();
    besides.add(run);
    return () => void besides.delete(run);
  }, [wanted]);
}

export const askBesides = (): void => besides.forEach((run) => run());
