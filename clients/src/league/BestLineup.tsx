/** The best lineup as a table: one row a seat, with the likely scores. Shared by the Lineup
 * tab and, on a wide screen, This week. */
import type { JSX } from "preact";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { DEFENDER_SLOTS } from "../core/idp";
import { Pic } from "./pics";
import { Counted, shownPoints } from "./counted";

/** The likely scores, or "final" once his game is over. "3–12"; with a score below zero,
 * "-4 to 8" so the signs don't run together. */
export function range(player: LineupPlayerOut): string {
  if (typeof player.scored === "number" && player.low === player.high) return "final";
  const [a, b] = [player.low.toFixed(0), player.high.toFixed(0)];
  return a.startsWith("-") || b.startsWith("-") ? `${a} to ${b}` : `${a}–${b}`;
}

export function BestLineupTable(props: { readonly lineup: LineupOut }): JSX.Element {
  const { lineup } = props;
  return (
    <table class="otl-table">
      <thead>
        <tr>
          <th scope="col">Slot and player</th>
          <th scope="col">Range</th>
          <th scope="col">Pts</th>
        </tr>
      </thead>
      <tbody>
        {lineup.best
          .filter((seat) => seat.player !== null || !DEFENDER_SLOTS.includes(seat.slot))
          .map((seat, i) => (
            <tr key={`${seat.slot}-${i}`}>
              <td>
                <span class="otl-seat">
                  <span class="otl-slot">{seat.slot.replace("_", " ")}</span>{" "}
                  {seat.player !== null && <Pic player={seat.player} size="s" />}
                  <span class="otl-seat-who">
                    {seat.player === null ? "No one to start" : seat.player.name}
                    {seat.player?.locked === true && (
                      <span class="otl-locked">
                        {typeof seat.player.scored !== "number"
                          ? " locked"
                          : range(seat.player) === "final"
                            ? " played"
                            : ` locked, ${seat.player.scored.toFixed(1)} so far`}
                      </span>
                    )}
                    {(seat.player?.injury ?? null) !== null && (
                      <span class="otl-hurt"> {seat.player?.injury}</span>
                    )}
                    {seat.player !== null && <Counted player={seat.player} tag={false} />}
                  </span>
                </span>
              </td>
              <td class="num">{seat.player === null ? "–" : range(seat.player)}</td>
              <td class="num">
                {seat.player === null ? "–" : shownPoints(seat.player).toFixed(1)}
              </td>
            </tr>
          ))}
      </tbody>
    </table>
  );
}
