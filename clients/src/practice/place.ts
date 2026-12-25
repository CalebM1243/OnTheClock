import { useEffect, useRef } from "preact/hooks";

/** Where focus goes when a pressed button goes away (the page's line saying whose turn it
 * is), and the heading it goes to when a draft opens. */
export const TURN_ID = "otp-turn";
export const HEADING_ID = "otp-heading";

/** Nothing has focus, or a button that was just switched off (Firefox leaves it there). */
function nowhere(): boolean {
  const at = document.activeElement;
  return at === null || at === document.body || at.matches(":disabled");
}

/** Puts focus on the turn line when the page has lost it. */
export function toTurnLine(): void {
  if (nowhere()) document.getElementById(TURN_ID)?.focus({ preventScroll: true });
}

/** A pressed button in the board can go away, or be switched off, with the pick it made.
 * Once the answer is in, focus that was lost with it goes to the turn line. Returns what to
 * call on every press in the board. */
export function usePlaceKept(draft: unknown, busy: boolean): () => void {
  const pressed = useRef(false);
  useEffect(() => {
    if (busy || !pressed.current) return;
    pressed.current = false;
    toTurnLine();
  }, [draft, busy]);
  return () => (pressed.current = true);
}
