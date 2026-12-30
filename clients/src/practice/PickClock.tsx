/** The clock over a practice draft: the count on the person's own turn, or which team is
 * picking, with Pause and "Skip to my turn"; and the other teams' picks as they come. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { clockText } from "../core/format";
import type { TextStore } from "../dashboard/remembered";
import { Tap } from "../player/Tap";
import { tappedPick } from "../player/draft-players";
import { buzz, chime, loadChoice, TellMe, useSoundAfterTap } from "../ui/TurnAlert";
import type { AsShown } from "./as-shown";
import { leftOf, LOW_SECONDS, secondsOf, type Room, type Why } from "./clock";
import { pickedAt } from "./past-list";
import { Position } from "./Position";
import { TURN_ID } from "./place";
import { TICK_MS, type Pace } from "./use-room";

const PAUSED: Readonly<Record<Exclude<Why, "sending">, string>> = {
  you: "Paused",
  away: "Paused while you were away",
  offline: "Paused: the connection was lost",
};

/** Draws again while the count runs. */
function useLeft(room: Room): number {
  const [, again] = useState(0);
  useEffect(() => {
    if (room.endsAt === null) return undefined;
    const timer = setInterval(() => again((n) => n + 1), TICK_MS);
    return () => clearInterval(timer);
  }, [room.endsAt]);
  return secondsOf(leftOf(room, Date.now()));
}

/** Tells the person of their turn and of its last seconds, as the live page does: once
 * each, by buzz or sound if they asked for it, and in words for a screen reader. */
function useSaid(pace: Pace, left: number, storage: TextStore) {
  const { room, rolling } = pace;
  const [choice, setChoice] = useState(() => loadChoice(storage));
  useSoundAfterTap(choice.sound);
  const [said, setSaid] = useState("");
  const signal = (): void => {
    if (choice.buzz) buzz();
    if (choice.sound) chime();
  };
  const waited = useRef(false);
  useEffect(() => {
    if (rolling !== null) waited.current = true;
    else if (waited.current) signal();
  }, [rolling === null]);
  const timed = room.turn !== null;
  useEffect(() => {
    if (timed) setSaid(`Your turn. ${left} seconds.`);
  }, [room.turn]);
  const low = timed && room.endsAt !== null && left <= LOW_SECONDS && left > 0;
  useEffect(() => {
    if (!low) return;
    setSaid(`${LOW_SECONDS} seconds`);
    signal();
  }, [low]);
  const name = room.taken?.name;
  useEffect(() => {
    if (name !== undefined) setSaid(tookFor(name));
  }, [room.taken?.pickNo]);
  return { said, choice, setChoice };
}

const tookFor = (name: string): string => `Time ran out: ${name} was taken for you.`;

/** The strip's words: whose turn it is, and what stands under it. */
function wordsOf(pace: Pace, where: string): { readonly title: string; readonly line: string } {
  const { room, rolling } = pace;
  const { paused } = room;
  const held = paused === null || paused === "sending" ? null : PAUSED[paused];
  if (rolling === null) {
    if (held !== null) return { title: held, line: "You're on the clock" };
    const line = room.taken === null ? where : tookFor(room.taken.name);
    return { title: "You're on the clock", line };
  }
  if (held !== null) return { title: held, line: `${rolling.next.team} is picking` };
  const n = rolling.coming.length;
  const left = n === 1 ? "1 pick" : `${n} picks`;
  return {
    title: `${rolling.next.team} is picking`,
    line: rolling.toYou ? `${left} to your turn` : `${left} to the end`,
  };
}

function Buttons({ pace }: { readonly pace: Pace }): JSX.Element {
  const { room, rolling } = pace;
  const held = room.paused !== null && room.paused !== "sending";
  // The button that was pressed stays or changes its word; Skip goes away with its use.
  const skip = (): void => {
    pace.skip();
    document.getElementById(TURN_ID)?.focus({ preventScroll: true });
  };
  return (
    <div class="otp-clock-buttons">
      {rolling === null ? null : (
        <button type="button" class="otp-secondary" onClick={skip}>
          {rolling.toYou ? "Skip to my turn" : "Skip to the end"}
        </button>
      )}
      {rolling === null && room.turn === null ? null : (
        <button
          type="button"
          class={held ? "otp-goon" : "otp-secondary"}
          onClick={held ? pace.goOn : pace.pause}
        >
          {held ? "Go on" : "Pause"}
        </button>
      )}
    </div>
  );
}

export function PickClock(props: {
  readonly pace: Pace;
  readonly storage: TextStore;
  /** The person's pick now: "Round 3, pick 4". */
  readonly where: string;
}): JSX.Element {
  const { pace, storage } = props;
  const { room } = pace;
  const left = useLeft(room);
  const { said, choice, setChoice } = useSaid(pace, left, storage);
  const counting = room.turn !== null && room.seconds !== null;
  const { title, line } = wordsOf(pace, props.where);
  const held = room.paused !== null && room.paused !== "sending";
  const share = counting ? leftOf(room, Date.now()) / ((room.seconds ?? 1) * 1000) : 0;
  return (
    <section
      class="otp-clock"
      aria-label="Pick clock"
      data-mine={counting}
      data-low={counting && left <= LOW_SECONDS}
      data-held={held}
    >
      <p class="otp-sr" role="status">
        {said}
      </p>
      {counting ? (
        <span class="otp-count" role="timer" aria-label={`${left} seconds left`}>
          {clockText(left)}
        </span>
      ) : null}
      <div class="otp-clock-words">
        <strong>{title}</strong>
        {line === "" ? null : <span>{line}</span>}
      </div>
      <TellMe store={storage} choice={choice} words={false} onChoice={setChoice} />
      <Buttons pace={pace} />
      {counting ? (
        <i class="otp-clock-bar" aria-hidden="true" style={{ transform: `scaleX(${share})` }} />
      ) : null}
    </section>
  );
}

/** What stands in the panel's place while the other teams pick: the picks as they come,
 * newest first. The advice is for the person's turn, and comes with it. */
export function OthersPicking(props: {
  readonly rolling: AsShown;
  /** Who was taken for the person just now, as their time ran out. */
  readonly taken: string | null;
}): JSX.Element {
  const { draft, next } = props.rolling;
  return (
    <section class="otp-roll" aria-label="The other teams are picking">
      <p class="otp-roll-next">
        <b class="num">{next.at}</b>
        <span>{next.team} is picking</span>
      </p>
      {props.taken === null ? null : <p class="otp-roll-took">{tookFor(props.taken)}</p>}
      <ol>
        {[...draft.recent].reverse().map((pick) => (
          <li key={pick.pickNo} class={pick.isYou ? "otp-me ot-taps" : "ot-taps"}>
            <Tap player={tappedPick(pick, draft.teams)} size="m" />
            <span class="otp-name">
              {pick.name}
              <small>
                <Position position={pick.position} /> {pick.team}
              </small>
            </span>
            <b class="num">{pickedAt(pick, draft.teams)}</b>
          </li>
        ))}
      </ol>
    </section>
  );
}
