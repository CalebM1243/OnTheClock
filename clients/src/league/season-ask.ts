/** A page under More that opens first asks once whether the season is over (#2819), or the
 * draft still to come (#3217), after it has its content: the four tabs learn it from their
 * own reads. */
import { useEffect, useRef } from "preact/hooks";

import { DRAFT_GATED, readYear } from "./DraftGate";
import { isOver } from "./over-leagues";
import { LOADING } from "./page-focus";
import type { TabProps } from "./types";

export function useAskSeason(
  props: Omit<TabProps, "now">,
  view: string,
  frame: { readonly current: HTMLElement | null },
  say: { readonly over: (over: boolean) => void; readonly waiting: (waiting: boolean) => void },
): void {
  const first = useRef(view);
  const tell = useRef(say);
  tell.current = say;
  useEffect(() => {
    const root = frame.current;
    const page = first.current;
    if (root === null || DRAFT_GATED.has(page) || page === "leagues") return undefined;
    if (props.platform === "yahoo" || isOver(props)) return undefined;
    let live = true;
    let watcher: MutationObserver | null = null;
    const ask = (): boolean => {
      if (root.querySelector(LOADING) !== null) return false;
      watcher?.disconnect();
      void readYear(props).then(({ over, waiting }) => {
        if (!live) return;
        if (over !== undefined) tell.current.over(over);
        if (waiting) tell.current.waiting(true);
      });
      return true;
    };
    if (!ask()) {
      watcher = new MutationObserver(ask);
      watcher.observe(root, { childList: true, subtree: true });
    }
    return () => {
      live = false;
      watcher?.disconnect();
    };
  }, [props.token, props.platform, frame]);
}
