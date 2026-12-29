/** "Keep on this phone" (or device), beside Print (#1985): puts the sheet on the screen where it opens
 * with no signal. Shown only where the browser can do that. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { withTimeout } from "../core/timeout";
import { dropKeptSheet, keepSheet, keptSheetMade } from "../site/kept-sheet-store";

/** Where the sheet is the white page, not the phone's one list. */
const WIDE = "(min-width: 721px)";

/** The parts of the browser that keeping needs; without them there is no button. */
export interface Keeper {
  readonly workers: Pick<ServiceWorkerContainer, "register" | "ready">;
  readonly caches: CacheStorage;
}

function keeper(): Keeper | null {
  if (typeof navigator === "undefined" || navigator.serviceWorker === undefined) return null;
  if (typeof caches === "undefined") return null;
  return { workers: navigator.serviceWorker, caches };
}

/** "Aug 28, 6:10 PM" on this device's clock. */
export const shortWhen = (at: Date): string =>
  at.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

/** Whether this browser can keep it (private windows can't), and when one was kept. */
function useKept(browser: Keeper | null) {
  const [able, setAble] = useState(false);
  const [made, setMade] = useState<Date | null>(null);
  useEffect(() => {
    if (browser === null) return undefined;
    let live = true;
    void browser.caches
      .keys()
      .then(() => keptSheetMade(browser.caches))
      .then((at) => {
        if (!live) return;
        setMade(at);
        setAble(true);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return { able, made, setMade };
}

export function KeepSheet(props: {
  /** The page to keep, written as of `at`. */
  readonly page: (at: Date) => string;
  readonly browser?: Keeper | null;
}): JSX.Element | null {
  const browser = props.browser === undefined ? keeper() : props.browser;
  const { able, made, setMade } = useKept(browser);
  const [state, setState] = useState<"" | "keeping" | "failed">("");
  if (browser === null || !able) return null;
  // A laptop is no phone.
  const here = window.matchMedia?.(WIDE).matches ? "device" : "phone";
  const keep = async (): Promise<void> => {
    setState("keeping");
    try {
      // The worker is what answers with no signal; nothing is asked about alerts.
      await withTimeout(
        browser.workers.register("../sw.js", { scope: "../" }).then(() => browser.workers.ready),
      );
      const at = new Date();
      await keepSheet(props.page(at), at, browser.caches);
      setMade(at);
      setState("");
    } catch {
      setState("failed");
    }
  };
  const remove = async (): Promise<void> => {
    await dropKeptSheet(browser.caches);
    setMade(null);
  };
  return (
    <div class="cs-keep cs-noprint">
      <p role="status">
        {made !== null && `Kept on this ${here}, made ${shortWhen(made)}. `}
        {state === "failed" && "This browser couldn't keep it. Print it instead."}
        {state !== "failed" && made !== null && "Open it once on draft day to check."}
      </p>
      <button
        type="button"
        class="cs-back"
        disabled={state === "keeping"}
        onClick={() => void keep()}
      >
        {made === null ? `Keep on this ${here}` : "Update"}
      </button>
      {made !== null && (
        <button type="button" class="cs-back" onClick={() => void remove()}>
          Remove
        </button>
      )}
    </div>
  );
}
