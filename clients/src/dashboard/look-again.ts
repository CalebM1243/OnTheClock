/**
 * When the Draft page reads its leagues again while it stays open: a phone left on it since
 * the morning must know that the order was set, or that the draft has begun.
 */
import { useEffect, useRef, useState } from "preact/hooks";

/** The least time between two reads. */
export const LOOK_GAP_MS = 60_000;
/** A draft that hasn't begun this long after its time isn't waited for by the minute. */
const WAIT_FOR_MS = 3 * 60 * 60_000;

/** Counts the times to read: when the page is looked at again, and each minute once `due` (the
 * next draft's time; null: none, or it is on) has passed. Never while the page is hidden. */
export function useLookAgain(due: number | null): number {
  const [looks, setLooks] = useState(0);
  const last = useRef(Date.now());
  useEffect(() => {
    const look = (): void => {
      const now = Date.now();
      if (document.visibilityState === "hidden" || now - last.current < LOOK_GAP_MS) return;
      last.current = now;
      setLooks((n) => n + 1);
    };
    const minute = (): void => {
      const late = due === null ? -1 : Date.now() - due;
      if (late >= 0 && late < WAIT_FOR_MS) look();
    };
    document.addEventListener("visibilitychange", look);
    const timer = setInterval(minute, LOOK_GAP_MS);
    return () => {
      document.removeEventListener("visibilitychange", look);
      clearInterval(timer);
    };
  }, [due]);
  return looks;
}
