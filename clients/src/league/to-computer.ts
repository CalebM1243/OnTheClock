/** Getting an ESPN league from the person's computer: whether this is a phone, how it can pass
 * a link on, and looking again when they come back (EspnSteps.tsx, EspnAgain.tsx). */
import { useEffect, useRef } from "preact/hooks";

import { isPhone, needsChrome, type ShareDeps } from "../getext/load";

/** Coming back to the page asks again, but not more often than this. */
const LOOK_EVERY_MS = 5_000;

export function onPhone(): boolean {
  if (typeof navigator === "undefined" || typeof matchMedia !== "function") return false;
  return isPhone(navigator.userAgent, matchMedia("(pointer: coarse)").matches);
}

export function inOtherBrowser(): boolean {
  return typeof navigator !== "undefined" && needsChrome(navigator.userAgent, onPhone());
}

/** Asks again when the person comes back to the page. */
export function useLookOnReturn(onLook: () => void): void {
  const look = useRef(onLook);
  look.current = onLook;
  useEffect(() => {
    let last = Date.now();
    const back = (): void => {
      if (document.visibilityState !== "visible" || Date.now() - last < LOOK_EVERY_MS) return;
      last = Date.now();
      look.current();
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => {
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("focus", back);
    };
  }, []);
}

/** This browser's own ways to pass a link on. */
export function sharing(): Pick<ShareDeps, "share" | "copy"> {
  return {
    share:
      typeof navigator.share === "function"
        ? (data: { title: string; url: string }) => navigator.share(data)
        : undefined,
    copy:
      typeof navigator.clipboard?.writeText === "function"
        ? (text: string) => navigator.clipboard.writeText(text)
        : undefined,
  };
}
