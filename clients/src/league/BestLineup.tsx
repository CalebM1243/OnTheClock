/** The best lineup as a table: one row a seat, with the likely scores (the Lineup tab). */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { PlayerMeta } from "../ui/PlayerMeta";
import { ifHePlays, range, shownPoints } from "./counted";
import { meetsOf } from "./Meets";
import { SlotName } from "./slot-name";
import { Bench, spares } from "./Bench";
import { holeRowId, outWord } from "./fix-row";
import { stageOf } from "./matchup-words";
import { type ClockLine, clockLine } from "./clock-line";
import { Gain, useGain } from "./gain";
import { BEAT, useMove } from "../ui/motion";
import { notRated, onHisBye, ratedSeats, rowWhen, satOut, seatStage } from "./seat-game";

/** What a row says to do with a player, in the words the changes above use. */
export type Told = "start" | "sit" | null;

/** The players the best lineup starts and the set one doesn't. */
function toStart(lineup: LineupOut): ReadonlySet<string> {
  const swaps = [...lineup.changes, ...lineup.holes.map((hole) => hole.fix)];
  return new Set(swaps.flatMap((swap) => (swap?.start ? [swap.start.playerId] : [])));
}

/** The players the changes and the hole fixes above say to sit. */
function toSit(lineup: LineupOut): ReadonlySet<string> {
  const swaps = [...lineup.changes, ...lineup.holes.map((hole) => hole.fix)];
  return new Set(swaps.flatMap((swap) => (swap?.sit ? [swap.sit.playerId] : [])));
}

/** The starters nobody on the bench can stand in for, with the word for why. */
function toComeOut(lineup: LineupOut): ReadonlyMap<string, string> {
  return new Map(
    lineup.holes.flatMap((hole) => {
      const word = hole.fix === null ? outWord(hole) : null;
      return hole.player && word !== null ? [[hole.player.playerId, word] as const] : [];
    }),
  );
}

/** Every ten points up to the lineup's highest likely score. */
function ticksTo(most: number): readonly number[] {
  return Array.from({ length: Math.floor(most / 10) + 1 }, (_, i) => i * 10);
}

type Seat = LineupOut["best"][number];

const across = (points: number, most: number): string =>
  `${(Math.min(1, Math.max(0, points / most)) * 100).toFixed(1)}%`;

/** The likely scores as a bar on one scale for the whole lineup, with a mark at the points
 * counted. One quiet color for all: red, green and amber mean something in this app.
 * The figures stand under his points (`Points`), so it is hidden from screen readers. */
function Bar(props: {
  readonly player: LineupPlayerOut;
  readonly most: number;
  /** Where it stands: a column of its own in a wide card, a line under his name in a narrow one. */
  readonly at: "column" | "line";
}): JSX.Element {
  const { player, most, at } = props;
  return (
    <span
      class={at === "column" ? "otl-range-bar" : "otl-range-bar otl-range-line"}
      aria-hidden="true"
      style={{
        "--a": across(player.low, most),
        "--b": across(player.high, most),
        "--p": across(shownPoints(player), most),
      }}
    />
  );
}

/** Once his game is on or over, what is known, on the same scale: a bar from 0 to his points so
 * far (#1833). While he plays there is a tick at the final score they point to; after the game
 * the server's projection is his score, so there is nothing left to mark. The same quiet color
 * as the range bars; the figures stand under his points, so it is hidden from screen readers. */
function SoFar(props: { readonly player: LineupPlayerOut; readonly most: number }): JSX.Element {
  const { player, most } = props;
  const playing = seatStage(player) === "playing";
  return (
    <span
      class="otl-range-bar otl-sofar"
      aria-hidden="true"
      data-tick={playing}
      style={{
        "--b": across(player.scored ?? 0, most),
        "--p": across(player.projected, most),
      }}
    />
  );
}

/** The scale over the bars, for a card wide enough for their column. */
function Scale({ most }: { readonly most: number }): JSX.Element {
  return (
    <span class="otl-range-scale" aria-hidden="true">
      {ticksTo(most).map((n) => (
        <i key={n} data-n={n} style={{ left: across(n, most) }} />
      ))}
    </span>
  );
}

/** His likely scores are worth a bar: we rate him, and his game is still to come. */
const isAhead = (player: LineupPlayerOut): boolean =>
  player.unrated !== true && seatStage(player) === "before";

/** His game is on or over and we rate him: his points so far are worth a bar. */
const hasBegun = (player: LineupPlayerOut): boolean =>
  player.unrated !== true && !notRated(player) && !satOut(player) && seatStage(player) !== "before";

/** What the chart column holds for one seat. */
function RangeCell({ seat, most }: { readonly seat: Seat; readonly most: number }): JSX.Element {
  const { player } = seat;
  if (player !== null && isAhead(player))
    return (
      <td class="num otl-range">
        <Bar player={player} most={most} at="column" />
        <span class="ot-sr">{range(player)}</span>
      </td>
    );
  if (player !== null && hasBegun(player))
    return (
      <td class="num otl-range">
        <SoFar player={player} most={most} />
      </td>
    );
  return <td class="num otl-range">{player?.unrated === true && "–"}</td>;
}

/** The slot, with his position under it where it doesn't say it (FLEX). */
function Slot(props: { readonly seat: Seat }): JSX.Element {
  const { player, slot } = props.seat;
  const position = player === null || player.position === slot ? null : player.position;
  return (
    <span class="otl-slot ot-hue" data-pos={player?.position ?? slot}>
      <SlotName slot={slot} />
      {position !== null && (
        <span class="op-pos" data-pos={position}>
          {" "}
          {position}
        </span>
      )}
    </span>
  );
}

/** The real game: the score, then the clock, each kept whole when the line wraps. */
function ClockWords(props: { readonly clock: ClockLine }): JSX.Element {
  const { score, time, live } = props.clock;
  return (
    <>
      <span class="otl-seat-score">{score}</span>{" "}
      <span class="otl-seat-when" data-live={live}>
        {time}
      </span>
    </>
  );
}

/** What he has done in his game so far ("6 rec, 84 yds, 1 TD"), on a line of its own between
 * his name and his game; nothing before his game, or when the stats couldn't be read. */
export function Did(props: { readonly player: LineupPlayerOut }): JSX.Element | null {
  const { line } = props.player;
  if (line === undefined || seatStage(props.player) === "before") return null;
  // Each part ("3 rec, 23 yds") stays whole when the line wraps.
  const parts = line.split(" \u00b7 ");
  return (
    <span class="otl-seat-did">
      {parts.map((part, i) => (
        <span key={part}>{i < parts.length - 1 ? `${part} \u00b7 ` : part}</span>
      ))}
    </span>
  );
}

/** On a laptop, a starter to come out says so in his row, and leads to what to do about it. */
function ToOut(props: {
  readonly player: LineupPlayerOut;
  readonly word: string | undefined;
}): JSX.Element | null {
  if (props.word === undefined) return null;
  const go = (): void => {
    const row = document.getElementById(holeRowId(props.player.playerId));
    row?.scrollIntoView({ block: "center" });
    row?.focus();
  };
  return (
    <button type="button" class="otl-seat-out" onClick={go}>
      {props.word}
      <span class="ot-sr">, what to do</span>
    </button>
  );
}

/** Who sits in a slot, and what to know about him. */
function SeatWho(props: {
  readonly seat: LineupOut["best"][number];
  /** False while the scores are an older read. */
  readonly current: boolean;
  /** The lineup's highest likely score. */
  readonly most: number;
  /** Why he is to come out, where the answer says so and nobody fills his spot. */
  readonly out: string | undefined;
  /** A bench player with no game this week. */
  readonly bye: boolean;
}): JSX.Element {
  const { player } = props.seat;
  if (player === null)
    return (
      <span class="otl-seat-who">
        <strong>No one to start</strong>
      </span>
    );
  // An injury tag is about a choice that has passed once his game is on.
  const started = seatStage(player) !== "before";
  const when = rowWhen(player, props.current);
  const clock = satOut(player)
    ? null
    : clockLine(player.team, player.game, seatStage(player), props.current);
  return (
    <span class="otl-seat-who">
      <strong>{player.name}</strong> <ToOut player={player} word={props.out} />
      <Did player={player} />
      <PlayerMeta
        // The score names his club and theirs, so neither is said twice.
        player={{
          team: clock === null ? player.team : null,
          injury: started ? null : player.injury,
        }}
        meets={clock === null && !started ? meetsOf(player) : undefined}
        notes={
          clock === null
            ? [
                props.bye && <span class="otl-seat-when">Bye</span>,
                when !== "" && <span class="otl-seat-when">{when}</span>,
                started ? null : ifHePlays(player),
              ]
            : [<ClockWords clock={clock} />]
        }
      />
      {isAhead(player) && !props.bye && <Bar player={player} most={props.most} at="line" />}
    </span>
  );
}

/** His real points once his game is on, over the final score they point to; before it, what
 * he counts for, over his likely scores. */
function Points(props: {
  readonly player: LineupPlayerOut;
  readonly told: Told;
  readonly bye: boolean;
}): JSX.Element {
  const { player, told, bye } = props;
  if (notRated(player)) return <span class="otl-seat-under">not rated</span>;
  // An unrated player's points stand alone: nothing is expected of him.
  const stage = player.unrated === true ? "done" : seatStage(player);
  const gain = useGain(player.playerId);
  // What he has just scored stands where his expected score does, for a few seconds.
  const figure = useMove<HTMLSpanElement>(gain, gain === null ? null : BEAT);
  return (
    <>
      <span ref={figure} class="otl-seat-fig" data-gain={gain === null ? undefined : gain > 0}>
        {(player.scored ?? shownPoints(player)).toFixed(1)}
      </span>
      {gain !== null && <Gain by={gain} class="otl-seat-under" />}
      {gain === null && stage === "playing" && (
        <span class="otl-seat-under"> proj {player.projected.toFixed(1)}</span>
      )}
      {stage === "before" && told !== null && (
        <span class="otl-seat-under otl-benched"> {told}</span>
      )}
      {stage === "before" && told === null && !bye && (
        <span class="otl-seat-under" aria-hidden="true">
          {range(player)}
        </span>
      )}
    </>
  );
}

/** One player's row: a seat of the lineup, or a place on the bench. */
export function SeatRow(props: {
  readonly seat: Seat;
  readonly current: boolean;
  readonly most: number;
  /** The table has a column for the bars. */
  readonly ranged: boolean;
  readonly out: string | undefined;
  readonly told: Told;
  /** Under the lineup: a little quieter, and a bye is said. */
  readonly spare?: boolean;
}): JSX.Element {
  const { seat, current, most, ranged, told } = props;
  const { player } = seat;
  const bye =
    props.spare === true && player !== null && player.meets === undefined && onHisBye(player);
  return (
    <tr class={props.spare === true ? "otl-spare" : undefined}>
      <td>
        <span class="otl-seat ot-taps">
          <Slot seat={seat} /> {player !== null && <Tap player={player} />}
          <SeatWho seat={seat} current={current} most={most} out={props.out} bye={bye} />
        </span>
      </td>
      {ranged && (bye ? <td class="num otl-range" /> : <RangeCell seat={seat} most={most} />)}
      <td class="num otl-seat-pts">
        {player === null ? "–" : <Points player={player} told={told} bye={bye} />}
      </td>
    </tr>
  );
}

export function BestLineupTable(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const starting = toStart(lineup);
  const sitting = toSit(lineup);
  const current = stageOf(lineup) !== "read";
  const out = toComeOut(lineup);
  // An unrated defender has a row for his name and points; an empty defender seat has none.
  const seats = lineup.best.filter(
    (seat) => seat.player?.unrated === true || ratedSeats([seat]).length > 0,
  );
  const everyone = [...lineup.best.map((seat) => seat.player), ...spares(lineup)];
  // The column holds a likely range before a game and the points so far after its kickoff, so
  // the scale stays while any player has either.
  const ranged = everyone.some(
    (player) => player !== null && (isAhead(player) || hasBegun(player)),
  );
  const most = Math.max(1, ...everyone.map((p) => Math.max(p?.high ?? 0, p?.scored ?? 0)));
  const row = { current, most, ranged };
  return (
    <table class="otl-table otl-seats" style={{ "--ten": across(10, most) }}>
      <caption class="ot-sr">Your best lineup</caption>
      <thead>
        <tr>
          <th scope="col">Slot and player</th>
          {ranged && (
            <th scope="col">
              <span class="otl-range-name">Range</span>
              <Scale most={most} />
            </th>
          )}
          <th scope="col">Pts</th>
        </tr>
      </thead>
      <tbody>
        {seats.map((seat, i) => {
          const id = seat.player?.playerId ?? "";
          return (
            <SeatRow
              key={`${seat.slot}-${i}`}
              {...row}
              seat={seat}
              out={out.get(id)}
              told={starting.has(id) ? "start" : null}
            />
          );
        })}
      </tbody>
      <Bench lineup={lineup} {...row} out={out} sitting={sitting} />
    </table>
  );
}
