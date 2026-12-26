import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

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

/** Puts focus on `selector` when the page has lost it: what was pressed went away. */
function toPlace(selector: string): void {
  const place = nowhere() ? document.querySelector<HTMLElement>(selector) : null;
  if (place === null) return;
  place.tabIndex = -1;
  place.focus({ preventScroll: true });
}

/** The end of a draft takes the board's buttons away: focus goes on to its heading. */
export function useEndHeading(id: string): void {
  useLayoutEffect(() => toPlace(`#${id}`), [id]);
}

/** Something that was `there` has left the page with the button pressed in it (a draft, for
 * the form; the list of past drafts): focus goes to the page's heading. */
export function useHeadingAfter(there: boolean): void {
  const was = useRef(false);
  useLayoutEffect(() => {
    if (was.current && !there) toPlace("h1");
    was.current = there;
  }, [there]);
}

/** A button that asks before it does something. Opening the question moves focus to it, so a
 * second press of Enter answers nothing; closing it (Stay, Escape) gives focus back. */
export function useQuestion() {
  const [asking, setAsking] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const question = useRef<HTMLDivElement>(null);
  const was = useRef(false);
  useLayoutEffect(() => {
    if (asking) question.current?.focus();
    else if (was.current) button.current?.focus();
    was.current = asking;
  }, [asking]);
  const stay = (): void => setAsking(false);
  return {
    asking,
    ask: () => setAsking(true),
    stay,
    button,
    /** For the question's box, with its `aria-labelledby`. */
    box: {
      class: "otp-confirm",
      role: "group" as const,
      tabIndex: -1,
      ref: question,
      onKeyDown: (event: KeyboardEvent) => {
        if (event.key === "Escape") stay();
      },
    },
  };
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
