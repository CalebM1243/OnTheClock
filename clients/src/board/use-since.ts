/** What changed for the players on the person's list since they last looked: the read, and
 * where the Board shows it. The card itself is a script of its own (since-later.tsx). */
import { createContext } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardFetch } from "./load";
import { askSince, sayGotIt, type SinceOut } from "./since-load";

const TWO_WEEKS_MS = 14 * 86_400_000;

interface Asked {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BoardFetch;
  readonly now?: () => number;
  /** Nothing is asked: the page is shut. */
  readonly off?: boolean;
}

export interface Since {
  /** Null until it is read, and when it can't be. */
  readonly out: SinceOut | null;
  readonly twoWeeks: () => Promise<void>;
  readonly gotIt: () => Promise<void>;
}

export function useSince(props: Asked): Since {
  const { fetch, serverUrl, token } = props;
  const [out, setOut] = useState<SinceOut | null>(null);
  useEffect(() => {
    if (props.off === true) return undefined;
    let live = true;
    void askSince(fetch, serverUrl, token).then((got) => {
      if (live) setOut(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, props.off]);
  const twoWeeks = async (): Promise<void> => {
    const now = props.now ?? Date.now;
    const from = new Date(now() - TWO_WEEKS_MS).toISOString().slice(0, 10);
    const got = await askSince(fetch, serverUrl, token, from);
    if (got !== null) setOut(got);
  };
  const gotIt = async (): Promise<void> => {
    const noted = await sayGotIt(fetch, serverUrl, token);
    if (!noted) return;
    // Ask again, so the card names the day it now counts from.
    const got = await askSince(fetch, serverUrl, token);
    setOut((was) => got ?? (was === null ? null : { ...was, players: [] }));
  };
  return { out, twoWeeks, gotIt };
}

/** The Board's read, for the My notes view, where the card always is. */
export const SinceContext = createContext<Since | null>(null);

/** How many players changed; 0 where there is nothing to tell. */
export const newsOf = (since: Since | null): number =>
  since === null || since.out === null || since.out.off || !since.out.hasList
    ? 0
    : since.out.players.length;

/**
 * Whether the card stands over the tiers. Decided once, as the list comes in (`listed`): a
 * card that is ready later would push the players down, so My notes gets a mark instead.
 * `hold`: something has changed and only the card's script is missing, so the list waits the
 * moment that takes.
 */
export function useOnTop(
  news: boolean,
  card: "coming" | "here" | "lost",
  listed: boolean,
): { readonly onTop: boolean; readonly hold: boolean } {
  const decided = useRef<boolean | null>(null);
  if (!listed) decided.current = null;
  const hold = listed && decided.current === null && news && card === "coming";
  if (listed && !hold) decided.current ??= news && card === "here";
  // It stays once the changes are read ("Got it"): it then says that nothing changed since.
  return { onTop: decided.current === true, hold };
}
