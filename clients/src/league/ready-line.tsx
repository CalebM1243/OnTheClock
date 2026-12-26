/**
 * "Is the page ready?" for screen readers (issue #1204). The League frame holds one status
 * line that is always there, so what is put in it is spoken. It says "Lineup ready" when a
 * loading line that was on screen goes away and the page has an answer, "Up to date" or
 * "Updated" after Refresh, and nothing when a read failed (the error is already an alert),
 * when the person went to another page meanwhile, or on the quiet re-reads the page does
 * by itself.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { announceReady, listen, type Say } from "./announce";
import { HEADING, LOADING } from "./page-focus";

/** A loading line of the page itself: the list under "Switch league" has its own, and the
 * page behind it is as ready as before. */
const loading = (root: HTMLElement): boolean =>
  [...root.querySelectorAll(LOADING)].some((line) => line.closest("#otl-chooser") === null);

/** Watches the frame: loading line(s) shown, then none and no error: "<page> ready". */
function useLoadingWatch(
  view: string,
  name: string,
  frame: { readonly current: HTMLElement | null },
): void {
  const current = useRef(view);
  current.current = view;
  const called = useRef(name);
  called.current = name;
  useEffect(() => {
    const root = frame.current;
    if (root === null) return undefined;
    let loadingIn: string | null = null;
    const look = (): void => {
      if (loading(root)) {
        loadingIn = current.current;
        return;
      }
      if (loadingIn === null) return;
      const was = loadingIn;
      loadingIn = null;
      if (was !== current.current) return;
      // A page with no heading and an error ended in failure: the alert speaks for it.
      if (root.querySelector('[role="alert"]') !== null && root.querySelector(HEADING) === null)
        return;
      announceReady(`${called.current} ready`);
    };
    look();
    const watcher = new MutationObserver(look);
    watcher.observe(root, { childList: true, subtree: true });
    return () => watcher.disconnect();
  }, [frame]);
}

/** The status line itself, and what keeps it fed. Put it once inside the frame. */
export function ReadyLine(props: {
  readonly view: string;
  /** What the open page is called now. */
  readonly name: string;
  readonly frame: { readonly current: HTMLElement | null };
}): JSX.Element {
  const [text, setText] = useState("");
  useLoadingWatch(props.view, props.name, props.frame);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const say: Say = (next) => {
      // Emptied first, so the same words said again are spoken again.
      setText("");
      clearTimeout(timer);
      timer = setTimeout(() => setText(next), 30);
    };
    const stop = listen(say);
    return () => {
      stop();
      clearTimeout(timer);
    };
  }, []);
  return (
    <p class="otl-sr" role="status" aria-atomic="true" data-ready-line>
      {text}
    </p>
  );
}
