/** The best lineup as a table: one row a seat, with the likely scores. Shared by the Lineup
 * tab and, on a wide screen, This week. */
import type { JSX } from "preact";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { DEFENDER_SLOTS } from "../core/idp";
import { Pic } from "./pics";
import { PlayerMeta } from "../ui/PlayerMeta";
import { ifHePlays, range, shownPoints } from "./counted";

/** The players the best lineup starts and the set one doesn't. */
function toStart(lineup: LineupOut): ReadonlySet<string> {
  const swaps = [...lineup.changes, ...lineup.holes.map((hole) => hole.fix)];
  return new Set(swaps.flatMap((swap) => (swap?.start ? [swap.start.playerId] : [])));
}

/** The likely scores as a bar on one scale for the whole lineup, with a mark at the points
 * counted, over the same scores in figures. */
function Range(props: { readonly player: LineupPlayerOut; readonly most: number }): JSX.Element {
  const { player, most } = props;
  const text = range(player);
  const at = (points: number): string =>
    `${(Math.min(1, Math.max(0, points / most)) * 100).toFixed(1)}%`;
  return (
    <span class="otl-range">
      {text !== "final" && (
        <span
          class="otl-range-bar"
          aria-hidden="true"
          style={{ "--a": at(player.low), "--b": at(player.high), "--p": at(shownPoints(player)) }}
        />
      )}
      <span>{text}</span>
    </span>
  );
}

/** Who sits in a slot, and what to know about him. */
function SeatWho(props: {
  readonly seat: LineupOut["best"][number];
  readonly benched: ReadonlySet<string>;
}): JSX.Element {
  const { player, slot } = props.seat;
  if (player === null)
    return (
      <span class="otl-seat-who">
        <strong>No one to start</strong>
      </span>
    );
  return (
    <span class="otl-seat-who">
      <strong>{player.name}</strong>
      {player.locked && (
        <span class="otl-locked">
          {typeof player.scored === "number"
            ? ` locked, ${player.scored.toFixed(1)} so far`
            : " locked"}
        </span>
      )}{" "}
      {/* His position only where the slot doesn't say it (FLEX). */}
      <PlayerMeta
        player={player.position === slot ? { ...player, position: null } : player}
        notes={[
          ifHePlays(player),
          props.benched.has(player.playerId) && <span class="otl-benched">benched</span>,
        ]}
      />
    </span>
  );
}

export function BestLineupTable(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  const benched = toStart(lineup);
  const most = Math.max(1, ...lineup.best.map((seat) => seat.player?.high ?? 0));
  return (
    <table class="otl-table otl-seats">
      <caption class="ot-sr">Your best lineup</caption>
      <thead>
        <tr>
          <th scope="col">Slot and player</th>
          <th scope="col">Range</th>
          <th scope="col">Pts</th>
        </tr>
      </thead>
      <tbody>
        {lineup.best
          // An empty defender seat is not "No one to start": we don't rate defenders.
          .filter((seat) => seat.player !== null || !DEFENDER_SLOTS.includes(seat.slot))
          .map((seat, i) => (
            <tr key={`${seat.slot}-${i}`}>
              <td>
                <span class="otl-seat">
                  <span class="otl-slot">{seat.slot.replace("_", " ")}</span>{" "}
                  {seat.player !== null && <Pic player={seat.player} />}
                  <SeatWho seat={seat} benched={benched} />
                </span>
              </td>
              <td class="num">
                {seat.player === null ? "–" : <Range player={seat.player} most={most} />}
              </td>
              <td class="num otl-seat-pts">
                {seat.player === null ? "–" : shownPoints(seat.player).toFixed(1)}
              </td>
            </tr>
          ))}
      </tbody>
    </table>
  );
}
