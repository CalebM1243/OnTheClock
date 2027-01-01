/** A block that says there's no connection asks again by itself (#1551): once when the
 * browser says it is back online, and when the app comes to the front. Never on a timer. */
import { useEffect, useRef } from "preact/hooks";

import { NO_CONNECTION, siteWhy } from "./problem-words";

/** A lost script's sentence, where the heading already says what didn't load. */
export const CHECK_INTERNET = "Check your internet, then try again.";

/** Asked at most this often, however many events come. */
export const APART_MS = 10_000;
/** Up to this long after the event, so that a crowd coming back doesn't ask at once. */
export const SPREAD_MS = 2_000;

/** Trouble that passes by itself: no connection, no answer, 502, 503 or 504. Never a
 * refusal (401, 404, 409, 429) or our own fault that stays (500). */
export function passes(message: string): boolean {
  if (message === NO_CONNECTION || message === CHECK_INTERNET) return true;
  if (/\(50[234]\)$/.test(message)) return true;
  return siteWhy(message) !== undefined;
}

/** When each block last asked by itself. Kept outside the block, which is gone while it
 * asks and drawn anew if that fails. */
const asked = new Map<string, number>();

export function forgetAsked(): void {
  asked.clear();
}

/** Whether this block has just asked by itself, so a screen reader has heard it already. */
export const askedLately = (what: string): boolean =>
  Date.now() - (asked.get(what) ?? -Infinity) < APART_MS;

const typing = (): boolean =>
  document.activeElement?.matches(
    "textarea, input:not([type=checkbox]):not([type=radio]), [contenteditable=true]",
  ) === true;

export function useAskAgain(what: string, again: (() => void) | undefined): void {
  const latest = useRef(again);
  latest.current = again;
  const wanted = again !== undefined;
  useEffect(() => {
    if (!wanted) return undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const back = (): void => {
      if (document.visibilityState === "hidden" || typing() || askedLately(what)) return;
      asked.set(what, Date.now());
      timer = setTimeout(() => latest.current?.(), Math.random() * SPREAD_MS);
    };
    window.addEventListener("online", back);
    document.addEventListener("visibilitychange", back);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("online", back);
      document.removeEventListener("visibilitychange", back);
    };
  }, [what, wanted]);
}
