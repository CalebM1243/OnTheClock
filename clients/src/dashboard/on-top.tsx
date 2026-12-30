/**
 * The draft in a small window that stays on top of the others (#3234). The page's own `#app`
 * is moved there as it stands, so the open tab, the team, what was typed and the connection
 * all stay; the code goes on running in the page. While a window like this is open the
 * browser doesn't slow the hidden page's timers (measured in Chromium 12-30: seven minutes
 * behind another tab, every second on time), so the clock needs none of its own.
 *
 * Only `import()` this, at the press (KeepOnTop.tsx).
 */
import { render, type JSX } from "preact";

import { panelMoved } from "../core/panel-window";
import type { TextStore } from "./app";

interface SmallWindows {
  requestWindow(size: { readonly width: number; readonly height: number }): Promise<Window>;
}

export const SIZE_KEY = "ontheclock.ontop.v1";
const FIRST_SIZE = { width: 380, height: 640 };
/** Narrower or lower than this the panel can't be read. */
const LEAST = { width: 320, height: 320 };
const MOST = 4000;

type Size = typeof FIRST_SIZE;

const within = (value: unknown, least: number): number | null =>
  typeof value === "number" && value >= least && value <= MOST ? Math.round(value) : null;

/** The size the person last gave the window, or the first one. */
export function loadSize(store: TextStore): Size {
  try {
    const kept = JSON.parse(store.getItem(SIZE_KEY) ?? "null") as Partial<Size> | null;
    const width = within(kept?.width, LEAST.width);
    const height = within(kept?.height, LEAST.height);
    if (width !== null && height !== null) return { width, height };
  } catch {
    // Nothing kept, or not ours: the first size.
  }
  return FIRST_SIZE;
}

/** The browser takes a line of its own out of the window as it opens (56 px in Chromium
 * 12-30), and that is not the person's doing: kept as it is, the window would open lower
 * each time. */
const SETTLE_MS = 1000;

/** Keeps the size the person gives the window: what was asked for, and by how much they have
 * changed it since it settled. */
function keepSize(store: TextStore, small: Window, asked: Size): void {
  const now = (): Size => ({ width: small.innerWidth, height: small.innerHeight });
  const opened = Date.now();
  let settled = now();
  small.addEventListener("resize", () => {
    const { width, height } = now();
    if (Date.now() - opened < SETTLE_MS) settled = { width, height };
    if (width === 0 || height === 0) return; // on its way out
    const size = {
      width: within(asked.width + width - settled.width, LEAST.width),
      height: within(asked.height + height - settled.height, LEAST.height),
    };
    if (size.width === null || size.height === null) return;
    try {
      store.setItem(SIZE_KEY, JSON.stringify(size));
    } catch {
      // Not kept: it opens at the size before.
    }
  });
}

const STYLES = 'style, link[rel="stylesheet"]';

/** Gives the small window the page's styles, colors and language, now and as they change
 * (a part of the page that loads later brings its own styles). Returns what ends it. */
function sameLook(to: Document): () => void {
  const copyRoot = (): void => {
    for (const { name, value } of document.documentElement.attributes)
      to.documentElement.setAttribute(name, value);
    for (const { name } of [...to.documentElement.attributes])
      if (!document.documentElement.hasAttribute(name)) to.documentElement.removeAttribute(name);
  };
  const copyStyles = (): void => {
    for (const old of to.head.querySelectorAll(STYLES)) old.remove();
    to.head.append(
      ...[...document.head.querySelectorAll(STYLES)].map((one) => to.importNode(one, true)),
    );
  };
  const base = to.createElement("base");
  base.href = location.href;
  // A small window can't go to another page: links open in a tab.
  base.target = "_blank";
  to.head.append(base);
  to.title = document.title;
  copyRoot();
  copyStyles();
  const root = new MutationObserver(copyRoot);
  root.observe(document.documentElement, { attributes: true });
  const styles = new MutationObserver((changes) => {
    // Not for the tab's title, which changes with every pick.
    const isStyle = (node: Node): boolean =>
      (node instanceof Element ? node : node.parentElement)?.matches(STYLES) === true;
    const touched = changes.flatMap((one) => [one.target, ...one.addedNodes, ...one.removedNodes]);
    if (touched.some(isStyle)) copyStyles();
  });
  styles.observe(document.head, { childList: true, subtree: true, characterData: true });
  return () => {
    root.disconnect();
    styles.disconnect();
  };
}

const AWAY_CSS = `
.otd-away { box-sizing: border-box; min-height: 100dvh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--ot-space-3); padding: var(--ot-space-4); text-align: center; }
.otd-away h1 { margin: 0; font: 700 var(--ot-text-title)/1.15 var(--ot-font-head); }
.otd-away p { margin: 0; max-width: 26em; color: var(--ot-muted); }
.otd-away button { min-height: 44px; margin-top: var(--ot-space-2); padding: 0 20px; border: 0; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
`;

/** What the page shows while the draft is out of it. */
function Away(props: { readonly onBack: () => void }): JSX.Element {
  return (
    <main class="otd-away">
      <style>{AWAY_CSS}</style>
      <h1>Your draft is in the small window</h1>
      <p>It stays on top of the draft room. Keep this tab open.</p>
      <button type="button" onClick={props.onBack}>
        Bring it back
      </button>
    </main>
  );
}

/** The keyboard goes on from the button that moved the draft, in whichever window it is. */
const focusButton = (app: HTMLElement): void =>
  app.querySelector<HTMLElement>(".otd-on-top")?.focus({ preventScroll: true });

/** Opens the window and moves the draft into it; must run right after a press. `onBack` runs
 * once the draft is back in the page, however that came about: the answer was called, or the
 * window was closed (by the person, or by another tab that opened one). */
export async function openOnTop(store: TextStore, onBack: () => void): Promise<() => void> {
  const windows = (globalThis as unknown as { documentPictureInPicture: SmallWindows })
    .documentPictureInPicture;
  const app = document.getElementById("app");
  if (app === null) throw new Error("the page has no draft to move");
  const size = loadSize(store);
  const small = await windows.requestWindow(size);
  const endLook = sameLook(small.document);
  const place = document.createElement("div");
  app.replaceWith(place);
  small.document.body.append(app);
  panelMoved(small);

  let isBack = false;
  const bring = (): void => {
    if (isBack) return;
    isBack = true;
    endLook();
    render(null, place);
    place.replaceWith(app);
    panelMoved(null);
    onBack();
    small.close();
    window.focus();
    focusButton(app);
  };
  render(<Away onBack={bring} />, place);
  small.addEventListener("pagehide", bring);
  keepSize(store, small, size);
  focusButton(app);
  return bring;
}
