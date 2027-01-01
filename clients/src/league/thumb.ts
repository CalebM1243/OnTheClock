/** The League page under a thumb, as hooks: a sideways drag changes tab, a tab comes in
 * from its side, and a pull down at the top reads the page again. */
import { useEffect, useLayoutEffect, useRef } from "preact/hooks";

import { MORE_ID } from "./MoreList";
import { pullAll } from "./pull-bus";
import { slideIn, takeEnterFrom } from "./tab-slide";
import { isMoreTab, MAIN_TABS, TABS, UNDER } from "./tabs";

type Frame = { readonly current: HTMLElement | null };

/** The tab row's order: the four tabs, then More. */
const ROW: readonly string[] = MAIN_TABS.map((tab) => tab.id);

/** Where a page lies in the row: a page opened from More lies after More. -1: not in it. */
export function placeOf(view: string, tabs = ROW): number {
  const row = [...tabs, MORE_ID];
  const at = row.indexOf(view);
  if (at >= 0) return at;
  return isMoreTab(view) && TABS.some((tab) => tab.id === view) ? row.length : -1;
}

/** The page a drag leads to from `view`: the tab beside it, and from a page under More back
 * to the More list. Null where the row ends. */
export function besideOf(view: string, step: -1 | 1, tabs = ROW): string | null {
  // A page opened from a tab goes back to it, and nowhere further.
  const under = UNDER[view];
  if (under !== undefined && tabs.includes(under)) return step < 0 ? under : null;
  const at = placeOf(view, tabs);
  return at < 0 ? null : ([...tabs, MORE_ID][at + step] ?? null);
}

/**
 * `held`: nothing moves while this is set (both lineups lie over the tab). `onAfresh` starts
 * the open page afresh, for a page that doesn't read itself again.
 */
export function useThumb(
  frame: Frame,
  view: string,
  tabs: readonly string[],
  held: boolean,
  pick: (id: string, frame: HTMLElement | null) => void,
  onAfresh: () => void,
): void {
  const it = { frame, view, tabs, held, onPick: (id: string) => pick(id, frame.current), onAfresh };
  const latest = useRef(it);
  latest.current = it;

  // The drags are a touch screen's: their code comes after the page, and only there.
  useEffect(() => {
    const el = frame.current;
    if (el === null || !(navigator.maxTouchPoints > 0)) return undefined;
    let live = true;
    let stop: (() => void) | undefined;
    void import("./thumb-touch").then(({ listen }) => {
      if (!live) return;
      stop = listen(
        el,
        {
          beside: (step) => {
            const { held: still, view: at, tabs: row } = latest.current;
            return still ? null : besideOf(at, step, row);
          },
          go: (id) => latest.current.onPick(id),
        },
        async () => {
          if (!(await pullAll())) latest.current.onAfresh();
        },
      );
    });
    return () => {
      live = false;
      stop?.();
    };
  }, []);

  // The tab that opens comes in from the side it lies on, whatever opened it.
  const last = useRef(it.view);
  useLayoutEffect(() => {
    const from = placeOf(last.current, tabs);
    const to = placeOf(it.view, tabs);
    last.current = it.view;
    const dragged = takeEnterFrom();
    const el = it.frame.current;
    if (el === null || from < 0 || to < 0 || from === to) return undefined;
    return slideIn(el, to > from ? 1 : -1, dragged ?? undefined);
  }, [it.view]);
}
