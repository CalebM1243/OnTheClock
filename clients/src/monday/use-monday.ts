/** Reading the Monday mock, and asking again while the server plays it. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { MondayOut } from "../core/api.gen";
import type { Client } from "../practice/load";
import { readMonday, switchOff, type League } from "./load";

/** How long to wait before asking again: longer each time, at most 30 seconds. */
export const pauseAfter = (asks: number): number => Math.min(30_000, 4_000 * 1.3 ** asks);
/** The page stops asking after this long. */
export const GIVE_UP_MS = 10 * 60_000;
export const STILL_WAITING = "Your league isn't drafted yet. It will be here when you come back.";

export interface Failed {
  readonly status: number;
  readonly message: string;
}

/** What to say of a refusal: the practice words are about a practice draft. */
export function failedWords(status: number, message: string): string {
  if (status === 401) return "Sign in to see your Monday mock.";
  if (status === 403) return "Sign in with your own account to use the Monday mock.";
  if (status === 404) return "There is no Monday mock here yet. Try again later.";
  return message;
}

export function useMonday(client: Client, league: League) {
  const [got, setGot] = useState<MondayOut | null>(null);
  const [failed, setFailed] = useState<Failed | null>(null);
  const [stopped, setStopped] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const waited = useRef(0);
  const asks = useRef(0);
  const live = useRef(true);
  useEffect(() => () => void (live.current = false), []);
  const read = (week?: string): void => {
    void readMonday(client, league, { week }).then((answer) => {
      if (!live.current) return;
      if (answer.ok) setGot(answer.value);
      else setFailed({ ...answer, message: failedWords(answer.status, answer.message) });
    });
  };
  useEffect(() => read(), [attempt]);
  const going = got?.state === "waiting" || got?.state === "playing";
  useEffect(() => {
    if (!going || stopped) return undefined;
    const pause = pauseAfter(asks.current);
    const timer = setTimeout(() => {
      asks.current += 1;
      waited.current += pause;
      if (waited.current > GIVE_UP_MS) setStopped(true);
      else read();
    }, pause);
    return () => clearTimeout(timer);
  }, [got, stopped]);
  return {
    got,
    failed,
    stopped,
    set: setGot,
    /** Shows another Monday's draft. */
    week: read,
    again: (): void => {
      asks.current = 0;
      waited.current = 0;
      setStopped(false);
      setFailed(null);
      setGot(null);
      setAttempt((n) => n + 1);
    },
    /** Switches it off; what went wrong, or "". */
    remove: async (): Promise<string> => {
      const answer = await switchOff(client, league);
      return answer.ok ? "" : failedWords(answer.status, answer.message);
    },
  };
}
