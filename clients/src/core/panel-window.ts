/**
 * Which window the draft panel stands in. On the website it can be moved out of its tab into
 * a small window that stays on top (dashboard/on-top.tsx). The code still runs in the tab, so
 * what asks the browser about the window (its width, whether it can be seen) asks here. In
 * the extension and on every other page this is the page's own window.
 */
let small: Window | null = null;
const heard = new Set<() => void>();

/** The window the panel stands in now. */
export function panelWindow(): Window {
  return small ?? (globalThis as unknown as Window);
}

/** The panel has moved to `to`, or (null) back into its page. */
export function panelMoved(to: Window | null): void {
  small = to;
  for (const tell of [...heard]) tell();
}

/** Calls `tell` each time the panel has changed windows, until the answer is called. */
export function onPanelMoved(tell: () => void): () => void {
  heard.add(tell);
  return () => void heard.delete(tell);
}

const seen = (page: Document | undefined): boolean => page?.visibilityState === "visible";

/** Whether the person can see the panel: in the small window it is in sight although its tab
 * is behind the draft room. */
export function panelInSight(): boolean {
  return seen(document) || seen(small?.document);
}

/** Calls `tell` whenever `panelInSight` may have changed, until the answer is called. */
export function onSightChange(tell: () => void): () => void {
  let other: Document | null = null;
  const follow = (): void => {
    other?.removeEventListener("visibilitychange", tell);
    other = small?.document ?? null;
    other?.addEventListener("visibilitychange", tell);
  };
  const forget = onPanelMoved(() => {
    follow();
    tell();
  });
  follow();
  document.addEventListener("visibilitychange", tell);
  return () => {
    forget();
    other?.removeEventListener("visibilitychange", tell);
    document.removeEventListener("visibilitychange", tell);
  };
}
