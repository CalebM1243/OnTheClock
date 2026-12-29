/** Everyone who isn't in the lineup, under it in the same table (issue #2948): the bench,
 * then injured reserve. A kept answer from before the server sent them draws neither. */
import type { JSX } from "preact";

import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { SeatRow, type Told } from "./BestLineup";

/** The players under the lineup. */
export const spares = (lineup: LineupOut): readonly LineupPlayerOut[] => [
  ...(lineup.bench ?? []),
  ...(lineup.reserve ?? []),
];

function benchHeading(lineup: LineupOut): string {
  // The platform picks a best ball lineup itself, so during games these are what it leaves.
  return lineup.bestBall === true && lineup.live !== undefined ? "Not counted so far" : "Bench";
}

function reserveHeading(players: readonly LineupPlayerOut[]): string {
  return players.some((p) => p.taxi === true) ? "Injured reserve and taxi" : "Injured reserve";
}

interface Shared {
  readonly current: boolean;
  readonly most: number;
  readonly ranged: boolean;
  readonly out: ReadonlyMap<string, string>;
  readonly sitting: ReadonlySet<string>;
}

function Group(
  props: Shared & { readonly heading: string; readonly players: readonly LineupPlayerOut[] },
): JSX.Element | null {
  const { heading, players, current, most, ranged, out, sitting } = props;
  if (players.length === 0) return null;
  const told = (id: string): Told => (sitting.has(id) ? "sit" : null);
  return (
    <tbody>
      <tr class="otl-group">
        <th scope="rowgroup" colSpan={ranged ? 3 : 2}>
          {heading}
        </th>
      </tr>
      {players.map((player) => (
        <SeatRow
          key={player.playerId}
          seat={{ slot: player.position ?? "BN", player }}
          current={current}
          most={most}
          ranged={ranged}
          out={out.get(player.playerId)}
          told={told(player.playerId)}
          spare
        />
      ))}
    </tbody>
  );
}

export function Bench(props: Shared & { readonly lineup: LineupOut }): JSX.Element {
  const { lineup, ...shared } = props;
  const reserve = lineup.reserve ?? [];
  return (
    <>
      <Group {...shared} heading={benchHeading(lineup)} players={lineup.bench ?? []} />
      <Group {...shared} heading={reserveHeading(reserve)} players={reserve} />
    </>
  );
}
