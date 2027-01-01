/**
 * Where keyboard focus goes when a League page is opened from inside the page (issue #1204):
 * a jump ("Start (player)", "See the pickup on Waivers"), the More list, a league chosen in
 * the chooser. Never the four tab buttons, a first load or Back: they leave focus alone.
 *
 * Focus lands at once, on the page's loading line (`data-loading`, `tabindex="-1"`) so it is
 * never lost while the answer is on the way. When the page's own heading arrives
 * (`data-page-heading`) focus moves there, but only while it is still on the loading line or
 * lost: a person who has moved on keeps the place they chose. A page that fails ends on its
 * error. Only a view's `data-page-heading` counts: never a card further down (the alerts
 * cards, the news) that happens to be the first heading on the page.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import { LOAD_TIMEOUT_MS } from "./load";

export const HEADING = "[data-page-heading]";
export const LOADING = "[data-loading]";
const FAILED = '[role="alert"]';
/** A page can be read for the longest load allowed, plus the wait for the league's state
 * before it: focus waits that long, and no longer. */
export const FOCUS_WAIT_MS = LOAD_TIMEOUT_MS + 10_000;

function find(root: HTMLElement, selector: string): HTMLElement | null {
  return (
    Array.from(root.querySelectorAll<HTMLElement>(selector)).find(
      (found) => found.closest("footer, [hidden]") === null,
    ) ?? null
  );
}

function focusIt(target: HTMLElement, top: boolean): void {
  if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
  target.focus({ preventScroll: true });
  if (top) globalThis.scrollTo?.(0, 0);
}

/** Focus is on nothing in particular: the page body, or a loading line (maybe gone). */
function isFree(root: HTMLElement): boolean {
  const here = document.activeElement;
  if (here === null || here === document.body) return true;
  return here instanceof HTMLElement && here.matches(LOADING) && root.contains(here);
}

/** The best place to put focus now: the heading, else the error, else the loading line. */
function target(root: HTMLElement): { readonly el: HTMLElement | null; readonly done: boolean } {
  const heading = find(root, HEADING);
  if (heading !== null) return { el: heading, done: true };
  const failed = find(root, FAILED);
  if (failed !== null) return { el: failed, done: true };
  return { el: find(root, LOADING), done: false };
}

/**
 * `arm(page)` marks the page about to open (or, with `arm()` alone, a reread of the same view
 * such as a league just chosen) as one that takes focus. The mark names its page and its
 * round: an effect for an earlier page can run late (a slow phone, or a quick second tap) and
 * must not take the mark of the next one.
 */
export function usePageFocus(view: string, frame: { readonly current: HTMLElement | null }) {
  const armed = useRef<{ readonly view: string; readonly round: number } | null>(null);
  const rounds = useRef(0);
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (armed.current?.view !== view || armed.current.round !== round) return undefined;
    armed.current = null;
    const root = frame.current;
    if (root === null) return undefined;
    const first = target(root);
    // To the top at once: a page opened from far down a list shows its start while it loads.
    if (first.el !== null) focusIt(first.el, true);
    if (first.done) return undefined;
    let started = first.el !== null;
    const watcher = new MutationObserver(() => {
      if (!isFree(root)) return void stop();
      const next = target(root);
      if (next.el === null || next.el === document.activeElement) return;
      focusIt(next.el, next.done || !started);
      started = true;
      if (next.done) stop();
    });
    const stop = (): void => {
      watcher.disconnect();
      clearTimeout(timer);
    };
    const timer = setTimeout(stop, FOCUS_WAIT_MS);
    watcher.observe(root, { childList: true, subtree: true });
    return stop;
  }, [view, round]);
  return (page = view): void => {
    rounds.current += 1;
    armed.current = { view: page, round: rounds.current };
    setRound(rounds.current);
  };
}
