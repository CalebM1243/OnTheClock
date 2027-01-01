/**
 * Some pages put the person's own players first once their league has been read, a moment
 * after the page's own numbers. Drawn at once, everything then moves down or changes places
 * under a finger (a list by up to a whole screen). So the grey shapes stay a little longer
 * instead: until both are in, and never more than `HOLD_MS` after the first.
 */
import { useEffect, useState } from "preact/hooks";

export const HOLD_MS = 600;

/** Whether to keep the shapes: `ready`, the page's own numbers are in; `settled`, the rest has
 * come or never will. Once let go it stays so. */
export function useHold(ready: boolean, settled: boolean): boolean {
  const [over, setOver] = useState(false);
  const waiting = ready && !settled;
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setTimeout(() => setOver(true), HOLD_MS);
    return () => clearTimeout(timer);
  }, [waiting]);
  return waiting && !over;
}
