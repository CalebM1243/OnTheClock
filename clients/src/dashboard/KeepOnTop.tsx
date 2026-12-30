/** "Keep on top" in the live draft's head (#3234): moves the panel into a small window that
 * stays over the draft room, and back. Only where the browser can (Chrome and Edge on a
 * computer); the moving itself (on-top.tsx) is fetched for the first press. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import { browserStore } from "../site/browser-store";

/** Whether this browser can keep a window of a page on top. Asked of the browser itself. */
export const canKeepOnTop = (): boolean => "documentPictureInPicture" in globalThis;

export const KEEP_ON_TOP_CSS = `
.otc-icon-btn.otd-on-top { width: auto; min-width: 32px; padding: 0 10px; gap: 6px; font: inherit; font-size: var(--ot-text-sm); font-weight: 600; white-space: nowrap; cursor: pointer; }
@media (max-width: 559px), (max-height: 479px) { .otd-on-top > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); } .otc-icon-btn.otd-on-top { padding: 0; } }
`;

const HELP = "The advice stays over every window, the draft room too.";
const ESPN_HELP = `${HELP} Keep ESPN's draft room open: the extension reads the picks there.`;
const FAILED = "The small window didn't open. Press Keep on top again.";

const OUT = "M4 5h16v14H4zM12 12h8v7h-8z";
const BACK = "M4 5h16v14H4zM15 14l-6-5M9 13V9h4";

interface OnTop {
  /** For the panel's head; null where the browser can't. */
  readonly button: JSX.Element | null;
  /** Said on the page when the window didn't open. */
  readonly problem: string | null;
}

/** `espn`: the draft's picks come from the extension in ESPN's draft room. */
export function useOnTop(espn: boolean): OnTop {
  const [isOut, setOut] = useState(false);
  const [failed, setFailed] = useState(false);
  const back = useRef<(() => void) | null>(null);
  const live = useRef(true);
  const busy = useRef(false);
  // A layout effect ends with the draft; a plain one some time after it.
  useLayoutEffect(
    () => () => {
      live.current = false;
      back.current?.(); // the draft was left: the page takes its place again
    },
    [],
  );
  const open = async (): Promise<void> => {
    if (busy.current) return; // a second press while the first is under way
    busy.current = true;
    setFailed(false);
    try {
      const { openOnTop } = await import("./on-top");
      const bring = await openOnTop(browserStore(), () => {
        back.current = null;
        if (live.current) setOut(false);
      });
      if (!live.current) {
        bring();
        return;
      }
      back.current = bring;
      setOut(true);
    } catch {
      if (live.current) setFailed(true);
    } finally {
      busy.current = false;
    }
  };
  if (!canKeepOnTop()) return { button: null, problem: null };
  const words = isOut ? "Bring it back" : "Keep on top";
  const help = isOut ? "Puts the draft back in its tab." : espn ? ESPN_HELP : HELP;
  return {
    problem: failed ? FAILED : null,
    button: (
      <button
        type="button"
        class="otc-icon-btn otd-on-top"
        title={isOut ? words : help}
        aria-description={help}
        onClick={() => (isOut ? back.current?.() : void open())}
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d={isOut ? BACK : OUT} />
        </svg>
        <span>{words}</span>
      </button>
    ),
  };
}
