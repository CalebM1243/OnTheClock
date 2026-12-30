/** Asking for the first rounds until they are played, for the card before a draft and for
 * an empty My plan. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { FirstRoundsOut } from "../core/api.gen";
import type { Client } from "../practice/load";
import {
  askFirstRounds,
  GIVE_UP_MS,
  pauseAfter,
  settingsFor,
  stopFirstRounds,
  type Asked,
} from "./first-rounds";

/** `played`: what there is to show, which before the end is the drafts that are in. */
export type Phase =
  | { readonly kind: "idle"; readonly played?: FirstRoundsOut | undefined }
  | {
      readonly kind: "working";
      readonly done: number;
      readonly total: number;
      readonly played?: FirstRoundsOut | undefined;
    }
  | { readonly kind: "done"; readonly played: FirstRoundsOut }
  | {
      readonly kind: "failed";
      readonly message: string;
      readonly played?: FirstRoundsOut | undefined;
    };

const TOO_LONG =
  "This is taking longer than usual. The drafts are still being played: try again in a few minutes.";

/** Asks until the drafts are played, with growing pauses, and stops after five minutes. */
async function play(
  client: Client,
  asked: Asked,
  tell: (phase: Phase) => void,
  wait: (ms: number) => Promise<boolean>,
  live: () => boolean,
): Promise<void> {
  const ready = await settingsFor(client, asked);
  // Dropped while the league was read: nothing may be started.
  if (!live()) return;
  if (!ready.ok) return void tell({ kind: "failed", message: ready.message });
  let waited = 0;
  let played: FirstRoundsOut | undefined;
  for (let asks = 0; waited <= GIVE_UP_MS; asks += 1) {
    const answer = await askFirstRounds(client, ready.settings);
    if (!answer.ok) return void tell({ kind: "failed", message: answer.message, played });
    const { state, done, total, message } = answer.value;
    if (state === "done") return void tell({ kind: "done", played: answer.value });
    if (state === "failed") {
      const why = message ?? "That didn't work. Try again.";
      return void tell({ kind: "failed", message: why, played });
    }
    // The server sends none until a few are in.
    if (answer.value.runs.length > 0) played = answer.value;
    tell({ kind: "working", done, total, played });
    const pause = pauseAfter(asks);
    waited += pause;
    if (!(await wait(pause))) return;
  }
  tell({ kind: "failed", message: TOO_LONG, played });
}

/** The work of one press, dropped when the card goes. A stop is told to the server only
 * once the ask in flight has ended, so that ask can't start the work again after it; and
 * the next press waits for the stop. */
export function usePlay(client: Client, asked: Asked) {
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const gone = useRef<(() => void) | null>(null);
  const turn = useRef<Promise<unknown>>(Promise.resolve());
  useEffect(() => () => gone.current?.(), []);
  /** `keep`: go on showing the drafts that are in. */
  const stop = (keep: boolean): void => {
    if (gone.current === null) return;
    gone.current();
    gone.current = null;
    setPhase((was) => ({ kind: "idle", played: keep ? was.played : undefined }));
    turn.current = turn.current.then(() => stopFirstRounds(client));
  };
  const start = (): void => {
    gone.current?.();
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let woken: ((go: boolean) => void) | undefined;
    gone.current = () => {
      live = false;
      clearTimeout(timer);
      woken?.(false);
    };
    const wait = (ms: number): Promise<boolean> =>
      new Promise((resolve) => {
        if (!live) return void resolve(false);
        woken = resolve;
        timer = setTimeout(() => resolve(true), ms);
      });
    setPhase({ kind: "working", done: 0, total: 0 });
    const tell = (next: Phase): void => {
      if (live) setPhase(next);
    };
    turn.current = turn.current.then(() =>
      live ? play(client, asked, tell, wait, () => live) : undefined,
    );
  };
  return { phase, start, stop };
}
