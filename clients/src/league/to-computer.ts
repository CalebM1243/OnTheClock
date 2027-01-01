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

/** While the page is on screen it looks this often by itself, and for this long: the extension
 * may be at work in another window, or on the computer beside this phone. */
export const LOOK_BY_ITSELF_MS = 10_000;
export const LOOK_BY_ITSELF_FOR_MS = 10 * 60_000;

/** Looks by itself while the page is on screen, for ten minutes from each time it is opened. */
export function useKeepLooking(onLook: () => void): void {
  const look = useRef(onLook);
  look.current = onLook;
  useEffect(() => {
    let until = Date.now() + LOOK_BY_ITSELF_FOR_MS;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible" && Date.now() <= until) look.current();
    }, LOOK_BY_ITSELF_MS);
    const opened = (): void => {
      until = Date.now() + LOOK_BY_ITSELF_FOR_MS;
    };
    document.addEventListener("visibilitychange", opened);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", opened);
    };
  }, []);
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
