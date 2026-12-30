/**
 * Practice from round 4, 7 or 10 (#3235): the choice under the draft spot, the wait while the
 * rounds before are picked, and the line over the first turn that says so.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { fillingRound, type Client, type PracticeSettings, type PracticeState } from "./load";

export type StartRoundAt = 1 | 4 | 7 | 10;
export type EarlyHand = "advice" | "plan";

const STARTS: readonly StartRoundAt[] = [1, 4, 7, 10];

/** The rounds of a draft with the settings as typed: one for each roster spot. */
export function typedRounds(settings: PracticeSettings): number {
  if (settings.slots !== undefined) {
    return Object.values(settings.slots).reduce((sum, n) => sum + n, 0);
  }
  const { lineup, flex, bench, kicker } = settings;
  const quarterbacks = lineup === "1qb" ? 1 : 2;
  // Two of each running back and receiver, a tight end and a defense.
  return quarterbacks + 6 + flex + bench + (kicker ? 1 : 0);
}

/** What is chosen, added to the start: nothing when it is round 1 or the draft is too short. */
export function withStart(
  body: PracticeSettings,
  from: StartRoundAt,
  early: EarlyHand,
  rounds: number,
): PracticeSettings {
  if (from === 1 || from > rounds) return body;
  const league = Boolean(body.sleeperLeague ?? body.espnLeague);
  return { ...body, startRound: from, ...(league && early === "plan" ? { early } : {}) };
}

/** "Start in round", and in a league who picks before it. Nothing in a draft too short. */
export function StartRound(props: {
  /** The draft's rounds; 0: not known, so every start is offered. */
  readonly rounds: number;
  readonly from: StartRoundAt;
  readonly early: EarlyHand;
  /** A league has a "My plan" to pick from. */
  readonly league: boolean;
  readonly onFrom: (from: StartRoundAt) => void;
  readonly onEarly: (early: EarlyHand) => void;
}): JSX.Element | null {
  const offered = STARTS.filter((round) => props.rounds === 0 || round <= props.rounds);
  if (offered.length < 2) return null;
  return (
    <div class="otp-from">
      <label>
        Start in round
        <select
          value={String(props.from)}
          onChange={(event) => {
            const picked = Number(event.currentTarget.value);
            props.onFrom(offered.find((round) => round === picked) ?? 1);
          }}
        >
          {offered.map((round) => (
            <option key={round} value={String(round)}>
              {round}
            </option>
          ))}
        </select>
      </label>
      {props.from === 1 || !props.league ? null : (
        <label>
          Picked for you by
          <select
            value={props.early}
            onChange={(event) =>
              props.onEarly(event.currentTarget.value === "plan" ? "plan" : "advice")
            }
          >
            <option value="advice">Our advice</option>
            <option value="plan">My plan</option>
          </select>
        </label>
      )}
    </div>
  );
}

const ASK_EVERY_MS = 700;

/** What the Start button says while the early rounds are picked; undefined otherwise. */
export function useFilling(api: Client, waiting: boolean): string | undefined {
  const [round, setRound] = useState<number | null>(null);
  useEffect(() => {
    if (!waiting) return;
    let live = true;
    const timer = setInterval(() => {
      void fillingRound(api).then((got) => live && got !== null && setRound(got));
    }, ASK_EVERY_MS);
    return () => {
      live = false;
      clearInterval(timer);
      setRound(null);
    };
  }, [api, waiting]);
  if (!waiting) return undefined;
  return round === null ? "Picking the early rounds for you…" : `Picking round ${round} for you…`;
}

/** Over the first turn of a draft that started later: what was done before it. */
export function PickedForYou({ draft }: { readonly draft: PracticeState }): JSX.Element | null {
  const from = draft.startRound ?? 1;
  if (from === 1 || !draft.yourTurn || draft.clock?.round !== from) return null;
  return (
    <p class="otp-note otp-picked-for" role="status">
      Rounds 1 to {from - 1} were picked for you.
    </p>
  );
}
