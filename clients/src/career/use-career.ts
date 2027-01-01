/** Asks again while the server is still reading, a few leagues at a time. */
import { useEffect, useState } from "preact/hooks";

import { loadCareer, loadEspnCareer, type Asking, type EspnLoaded, type Loaded } from "./load";

export const PAUSE_MS = 1_000;

export function useCareer(
  from: Asking,
  username: string,
): { readonly found: Loaded | null; readonly again: () => void } {
  const [found, setFound] = useState<Loaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { serverUrl, token, fetch } = from;
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let before = -1;
    const ask = (): void => {
      void loadCareer({ serverUrl, token, fetch }, username).then((read) => {
        if (!live) return;
        setFound(read);
        if (read.kind !== "ok") return;
        const { career } = read;
        // Only while it moves: a league that won't read must not be asked for ever.
        if (career.read < career.total && !career.stopped && career.read > before) {
          before = career.read;
          timer = setTimeout(ask, PAUSE_MS);
        }
      });
    };
    ask();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [serverUrl, token, fetch, username, attempt]);
  return { found, again: () => setAttempt((n) => n + 1) };
}

export function useEspnCareer(from: Asking): {
  readonly found: EspnLoaded | null;
  readonly again: () => void;
} {
  const [found, setFound] = useState<EspnLoaded | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { serverUrl, token, fetch } = from;
  useEffect(() => {
    let live = true;
    void loadEspnCareer({ serverUrl, token, fetch }).then((read) => {
      if (live) setFound(read);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch, attempt]);
  return { found, again: () => setAttempt((n) => n + 1) };
}
