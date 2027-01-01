/** Asking for the first rounds until they are played, for the card before a draft and for
 * an empty My plan; and for the ways to start, which wait in the same line (#3230). */
import { useEffect, useRef, useState } from "preact/hooks";

import type { FirstRoundsOut } from "../core/api.gen";
import type { Client, PracticeSettings, Answer } from "../practice/load";
import {
  askFirstRounds,
  GIVE_UP_MS,
  pauseAfter,
  settingsFor,
  stopFirstRounds,
  type Asked,
} from "./first-rounds";

/** An answer that is asked for again until it is whole. */
interface Playing {
  readonly state: "working" | "done" | "failed";
  readonly done: number;
  readonly total: number;
  readonly message: string | null;
}

export type Ask<T extends Playing> = (
  client: Client,
  settings: PracticeSettings,
) => Promise<Answer<T>>;

/** `played`: what there is to show, which before the end is the drafts that are in. */
export type Phase<T extends Playing = FirstRoundsOut> =
  | { readonly kind: "idle"; readonly played?: T | undefined }
  | {
      readonly kind: "working";
      readonly done: number;
      readonly total: number;
      readonly played?: T | undefined;
    }
  | { readonly kind: "done"; readonly played: T }
  | {
      readonly kind: "failed";
      readonly message: string;
      readonly played?: T | undefined;
    };

const TOO_LONG =
  "This is taking longer than usual. The drafts are still being played: try again in a few minutes.";

/** Asks until the drafts are played, with growing pauses, and stops after five minutes. */
async function play<T extends Playing>(
  client: Client,
  asked: Asked,
  ask: Ask<T>,
  some: (answer: T) => boolean,
  tell: (phase: Phase<T>) => void,
  wait: (ms: number) => Promise<boolean>,
  live: () => boolean,
): Promise<void> {
  const ready = await settingsFor(client, asked);
  // Dropped while the league was read: nothing may be started.
  if (!live()) return;
  if (!ready.ok) return void tell({ kind: "failed", message: ready.message });
  let waited = 0;
  let played: T | undefined;
  for (let asks = 0; waited <= GIVE_UP_MS; asks += 1) {
    const answer = await ask(client, ready.settings);
    if (!answer.ok) return void tell({ kind: "failed", message: answer.message, played });
    const { state, done, total, message } = answer.value;
    if (state === "done") return void tell({ kind: "done", played: answer.value });
    if (state === "failed") {
      const why = message ?? "That didn't work. Try again.";
      return void tell({ kind: "failed", message: why, played });
    }
    // The server sends none until a few are in.
    if (some(answer.value)) played = answer.value;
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
export function usePlayOf<T extends Playing>(
  client: Client,
  asked: Asked,
  /** Whether an answer from before the end has something to show. */
  some: (answer: T) => boolean,
) {
  const [phase, setPhase] = useState<Phase<T>>({ kind: "idle" });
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
  const start = (ask: Ask<T>): void => {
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
    const tell = (next: Phase<T>): void => {
      if (live) setPhase(next);
    };
    turn.current = turn.current.then(() =>
      live ? play(client, asked, ask, some, tell, wait, () => live) : undefined,
    );
  };
  /** Shows an answer that is already in hand. */
  const show = (played: T): void => {
    if (phase.kind === "working") stop(false);
    setPhase({ kind: "done", played });
  };
  return { phase, start, stop, show };
}

const anyRuns = (answer: FirstRoundsOut): boolean => answer.runs.length > 0;

export function usePlay(client: Client, asked: Asked) {
  const { phase, start, stop } = usePlayOf<FirstRoundsOut>(client, asked, anyRuns);
  return { phase, start: () => start(askFirstRounds), stop };
}
