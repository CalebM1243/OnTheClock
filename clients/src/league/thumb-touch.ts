/** The League page's two drags, in one piece of code that only a touch screen loads
 * (thumb.ts): sideways between tabs, and down at the top to read the page again. */
import { pullToRefresh } from "./pull-refresh";
import { swipeTabs, type SwipeTabs } from "./swipe-tabs";

/** Listens on `frame` until the returned function is called. */
export function listen(
  frame: HTMLElement,
  tabs: SwipeTabs,
  refresh: () => Promise<unknown>,
): () => void {
  const stopSwipe = swipeTabs(frame, tabs);
  const stopPull = pullToRefresh(frame, refresh);
  return () => {
    stopSwipe();
    stopPull();
  };
}
