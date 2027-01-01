/**
 * The whole screen: a clock, every game with the closest one largest, and the day's best
 * scores along the foot. On a TV it is drawn at 1280 x 720 and grown to fit, so every size
 * keeps its share of the height; a narrow screen gets a plain list.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AroundOut } from "../core/api.gen";
import { clockText } from "../core/clock";
import { keepScreenOn } from "../dashboard/wakelock";
import { useIdle, useWindowSize } from "../site/tv";
import { GameCard } from "./Card";
import { bestOf, type Card, cardsOf, TURN_MS, turnsOf, yoursFirst } from "./scores";

export const HIDE_MS = 60_000;
export const BEST_MS = 8_000;
export const SHIFT_MS = 5 * 60_000;
const NARROW = 700;
const WIDE = 1280;
const TALL = 720;
/** Where the picture stands in turn, so that nothing burns into a screen. */
const SHIFTS = [
  [0, 0],
  [4, 3],
  [-4, 3],
  [-3, -4],
  [4, -3],
] as const;

/** 0, 1, 2 and so on, one more every `ms`. */
function useBeat(ms: number): number {
  const [beat, setBeat] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setBeat((n) => n + 1), ms);
    return () => clearInterval(timer);
  }, [ms]);
  return beat;
}

function Clock({ now }: { readonly now: () => number }): JSX.Element {
  useBeat(5_000);
  return <p class="osu-clock">{clockText(now())}</p>;
}

/** "Fill the screen" and back, where the browser can. */
function FullScreen(): JSX.Element | null {
  const [full, setFull] = useState(false);
  useEffect(() => {
    const changed = (): void => setFull(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", changed);
    return () => document.removeEventListener("fullscreenchange", changed);
  }, []);
  if (document.documentElement.requestFullscreen === undefined) return null;
  const turn = (): void => {
    const done = full ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    void done.catch(() => undefined); // refused: the page fills the window as it is
  };
  return (
    <button type="button" class="ot-btn" onClick={turn}>
      {full ? "Leave full screen" : "Fill the screen"}
    </button>
  );
}

/** The best score, then the next two in turn; only the best where less motion is wanted. */
function Best({ around }: { readonly around: AroundOut }): JSX.Element | null {
  const beat = useBeat(BEST_MS);
  const best = bestOf(around);
  const reduced = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  const at = reduced || best.length === 0 ? 0 : beat % best.length;
  const side = best[at];
  if (side === undefined) return null;
  const rank = ["Highest score", "Second highest", "Third highest"][at] ?? "";
  return <p class="osu-best">{`${rank}: ${side.name}, ${(side.points ?? 0).toFixed(1)}`}</p>;
}

function Games({
  first,
  mine,
  lead,
  rest,
}: {
  readonly first: Card | null;
  readonly mine: string | undefined;
  readonly lead: Card | null;
  readonly rest: readonly Card[];
}): JSX.Element {
  // One row for up to three cards, two rows up to eight, four rows for a list of teams.
  const half = Math.min(4, Math.ceil(rest.length / 2));
  const columns = rest.length <= 3 ? Math.max(1, rest.length) : half;
  return (
    <ul class="osu-grid" style={{ "--columns": String(columns) }}>
      {first === null ? null : <GameCard card={first} mine={mine} />}
      {lead === null ? null : <GameCard card={lead} lead />}
      {rest.map((card) => (
        <GameCard key={card[0].teamId} card={card} />
      ))}
    </ul>
  );
}

/** What runs along the foot: the best scores, who is off, which turn and how old. */
function Foot(props: {
  readonly around: AroundOut;
  readonly age: string | null;
  readonly turn: string | null;
}): JSX.Element {
  const { around } = props;
  return (
    <footer class="osu-foot">
      <Best around={around} />
      {around.idle.length > 0 && <p>{`No game this week: ${around.idle.join(", ")}.`}</p>}
      {props.turn !== null && <p>{props.turn}</p>}
      {props.age !== null && <p class="osu-age">{props.age}</p>}
    </footer>
  );
}

export function Board(props: {
  readonly around: AroundOut;
  readonly now: () => number;
  /** What the reader should know about the scores' age, small. */
  readonly age: string | null;
  readonly back: ComponentChildren;
  /** Your team, for a phone's list. */
  readonly mine?: string | undefined;
}): JSX.Element {
  const { around } = props;
  const { width, height } = useWindowSize();
  const idle = useIdle(HIDE_MS);
  const shift = SHIFTS[useBeat(SHIFT_MS) % SHIFTS.length] ?? SHIFTS[0];
  useEffect(() => keepScreenOn(), []);
  // One list for both: your game is told from the others by being the same card.
  const cards = cardsOf(around);
  const { lead, turns } = turnsOf(cards, around.idle.length);
  const turn = useBeat(TURN_MS) % turns.length;
  const narrow = width < NARROW;
  // Nothing is marked on a TV: the whole league watches it.
  const mine = narrow ? props.mine : undefined;
  const games = yoursFirst(cards, mine, lead, turns[turn] ?? []);
  const scale = Math.min(width / WIDE, height / TALL);
  const style = narrow
    ? undefined
    : {
        width: `${width / scale}px`,
        height: `${height / scale}px`,
        transform: `translate(${shift[0]}px, ${shift[1]}px) scale(${scale})`,
      };
  return (
    <div class={narrow ? "osu osu-narrow" : "osu osu-wide"} data-idle={idle ? "" : undefined}>
      <div class="osu-stage" style={style}>
        <header class="osu-top">
          <h1 data-page-heading="">{(around.before ?? false) ? "This week's games" : "Scores"}</h1>
          <Clock now={props.now} />
          <div class="osu-buttons" hidden={idle && !narrow}>
            {!narrow && <FullScreen />}
            {props.back}
          </div>
        </header>
        {narrow && <p class="osu-note">Better on a big screen.</p>}
        <Games {...games} mine={mine} />
        <Foot
          around={around}
          age={props.age}
          turn={turns.length > 1 ? `Games ${turn + 1} of ${turns.length}` : null}
        />
      </div>
    </div>
  );
}
