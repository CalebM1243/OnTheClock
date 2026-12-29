/**
 * Back closes what is open over the advice, on the website only: the site hands in the way
 * to take a history entry. The extension gives nothing, so it never touches the draft
 * room's history.
 */
import { createContext } from "preact";
import { useContext, useLayoutEffect, useRef } from "preact/hooks";

export interface OverStep {
  /** Go back past it, as Back does (only for what stands on top). */
  readonly back: () => void;
  /** Stop listening: what stood there is gone with its page. */
  readonly stop: () => void;
  /** It closed by itself: its entry goes too, now or once what stands over it has gone,
   * so no Back is left that does nothing. */
  readonly drop: () => void;
  /** Give its entry another address: what stands there has changed. */
  readonly readdress?: (url: string) => void;
}

export type Over = (onGone: () => void, url?: string) => OverStep;

export const OverContext = createContext<Over | null>(null);

export function useBackCloses(open: boolean, close: () => void): void {
  const over = useContext(OverContext);
  const latest = useRef(close);
  latest.current = close;
  useLayoutEffect(() => {
    if (!open || over === null) return;
    return over(() => latest.current()).drop;
  }, [open, over]);
}
