/** After a jump from the player view: brings his row into view once the page has drawn it.
 * It gives up when the person scrolls, taps or types first, or when he is not on the page. */
import { FOCUS_WAIT_MS } from "../league/page-focus";

const HANDS_ON = ["wheel", "touchstart", "pointerdown", "keydown"] as const;

export function showRow(playerId: string, waitMs = FOCUS_WAIT_MS): void {
  const find = (): Element | undefined =>
    [...document.querySelectorAll<HTMLElement>(".ot-tap")].find(
      (row) => row.dataset.player === playerId,
    );
  const look = (): void => {
    if (find() === undefined) return;
    stop();
    // A page that has just arrived goes to its top first (page-focus.ts): after that.
    requestAnimationFrame(() => find()?.scrollIntoView({ block: "center" }));
  };
  const watcher = new MutationObserver(look);
  const stop = (): void => {
    watcher.disconnect();
    clearTimeout(timer);
    for (const kind of HANDS_ON) removeEventListener(kind, stop);
  };
  const timer = setTimeout(stop, waitMs);
  for (const kind of HANDS_ON) addEventListener(kind, stop, { passive: true });
  watcher.observe(document.body, { childList: true, subtree: true });
}
