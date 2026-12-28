/** The draft on screen. The hosting window keeps every change at once and tells the TV
 * window, which only listens. */
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { CHANNEL, draftFrom, HOST_KEY, parseDraft, readDraft, writeDraft } from "./keep";
import type { Draft } from "./model";

const channel = (): BroadcastChannel | null =>
  typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel(CHANNEL);

export interface Kept {
  readonly draft: Draft | null;
  /** False once the browser refused to keep a change. */
  readonly saved: boolean;
  readonly set: (draft: Draft | null) => void;
}

export function useDraft(store: TextStore, listening: boolean): Kept {
  const [draft, setDraft] = useState(() => readDraft(store));
  const [saved, setSaved] = useState(true);
  const out = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    const open = channel();
    out.current = open;
    if (listening && open !== null) {
      open.onmessage = (event: MessageEvent<unknown>) => setDraft(draftFrom(event.data));
    }
    // Where there is no channel, the browser still says when another window wrote.
    const wrote = (event: StorageEvent): void => {
      if (event.key === HOST_KEY) setDraft(parseDraft(event.newValue));
    };
    if (listening) window.addEventListener("storage", wrote);
    return () => {
      window.removeEventListener("storage", wrote);
      open?.close();
      out.current = null;
    };
  }, [listening]);
  const set = useCallback(
    (next: Draft | null) => {
      setDraft(next);
      setSaved(writeDraft(store, next));
      out.current?.postMessage(next);
    },
    [store],
  );
  return { draft, saved, set };
}

/** The time, again every quarter second while `running`. */
export function useTime(now: () => number, running: boolean): number {
  const [time, setTime] = useState(now);
  useEffect(() => {
    setTime(now());
    if (!running) return undefined;
    const timer = setInterval(() => setTime(now()), 250);
    return () => clearInterval(timer);
  }, [now, running]);
  return time;
}
