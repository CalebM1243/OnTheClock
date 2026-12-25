/** The best lineup as a table: one row a seat, with the likely scores (the Lineup tab). */
import type { JSX } from "preact";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { DEFENDER_SLOTS } from "../core/idp";
import { Pic } from "./pics";
import { PlayerMeta } from "../ui/PlayerMeta";
import { ifHePlays, range, shownPoints } from "./counted";
import { SlotName } from "./slot-name";
import { stageOf } from "./MatchupCard";
import { type ClockLine, clockLine } from "./clock-line";
import { satOut, seatStage, seatWhen } from "./seat-game";

/** The players the best lineup starts and the set one doesn't. */
function toStart(lineup: LineupOut): ReadonlySet<string> {
  const swaps = [...lineup.changes, ...lineup.holes.map((hole) => hole.fix)];
  return new Set(swaps.flatMap((swap) => (swap?.start ? [swap.start.playerId] : [])));
}

/** The likely scores as a bar on one scale for the whole lineup, with a mark at the points
 * counted. The figures stand under his points (`Points`). */
function Range(props: { readonly player: LineupPlayerOut; readonly most: number }): JSX.Element {
  const { player, most } = props;
  const at = (points: number): string =>
    `${(Math.min(1, Math.max(0, points / most)) * 100).toFixed(1)}%`;
  return (
    <span class="otl-range">
      <span
        class="otl-range-bar"
        aria-hidden="true"
        style={{ "--a": at(player.low), "--b": at(player.high), "--p": at(shownPoints(player)) }}
      />
      <span class="ot-sr">{range(player)}</span>
    </span>
  );
}

/** The slot, with his position under it where it doesn't say it (FLEX). */
function Slot(props: { readonly seat: LineupOut["best"][number] }): JSX.Element {
  const { player, slot } = props.seat;
  const position = player === null || player.position === slot ? null : player.position;
  return (
    <span class="otl-slot">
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

/** Who sits in a slot, and what to know about him. */
function SeatWho(props: {
  readonly seat: LineupOut["best"][number];
  /** False while the scores are an older read. */
  readonly current: boolean;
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
  const when = seatWhen(player, props.current);
  const clock = satOut(player)
    ? null
    : clockLine(player.team, player.game, seatStage(player), props.current);
  return (
    <span class="otl-seat-who">
      <strong>{player.name}</strong>{" "}
      <PlayerMeta
        // The score names his club and theirs, so neither is said twice.
        player={{
          team: clock === null ? player.team : null,
          injury: started ? null : player.injury,
        }}
        notes={
          clock === null
            ? [
                when !== "" && <span class="otl-seat-when">{when}</span>,
                started ? null : ifHePlays(player),
              ]
            : [<ClockWords clock={clock} />]
        }
      />
    </span>
  );
}

/** His real points once his game is on, over the final score they point to; before it, what
 * he counts for, over his likely scores. */
function Points(props: {
  readonly player: LineupPlayerOut;
  readonly benched: boolean;
}): JSX.Element {
  const { player, benched } = props;
  const stage = seatStage(player);
  return (
    <>
      {(player.scored ?? shownPoints(player)).toFixed(1)}
      {stage === "playing" && (
        <span class="otl-seat-under"> proj {player.projected.toFixed(1)}</span>
      )}
      {stage === "before" && benched && <span class="otl-seat-under otl-benched"> benched</span>}
      {stage === "before" && !benched && (
        <span class="otl-seat-under" aria-hidden="true">
          {range(player)}
        </span>
      )}
    </>
  );
}

export function BestLineupTable(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const benched = toStart(lineup);
  const current = stageOf(lineup) !== "read";
  // A defender seat has no row: we don't rate defenders, so there is no name or number for it.
  const seats = lineup.best.filter(
    (seat) => (seat.player?.position ?? null) !== null || !DEFENDER_SLOTS.includes(seat.slot),
  );
  // With every game over there is nothing left to show in that column.
  const ranged = seats.some(({ player }) => player === null || seatStage(player) !== "done");
  const most = Math.max(1, ...lineup.best.map((seat) => seat.player?.high ?? 0));
  return (
    <table class="otl-table otl-seats">
      <caption class="ot-sr">Your best lineup</caption>
      <thead>
        <tr>
          <th scope="col">Slot and player</th>
          {ranged && <th scope="col">Range</th>}
          <th scope="col">Pts</th>
        </tr>
      </thead>
      <tbody>
        {seats.map((seat, i) => (
          <tr key={`${seat.slot}-${i}`}>
            <td>
              <span class="otl-seat">
                <Slot seat={seat} /> {seat.player !== null && <Pic player={seat.player} />}
                <SeatWho seat={seat} current={current} />
              </span>
            </td>
            {ranged && (
              <td class="num">
                {seat.player === null
                  ? "–"
                  : seatStage(seat.player) !== "done" && <Range player={seat.player} most={most} />}
              </td>
            )}
            <td class="num otl-seat-pts">
              {seat.player === null ? (
                "–"
              ) : (
                <Points player={seat.player} benched={benched.has(seat.player.playerId)} />
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
