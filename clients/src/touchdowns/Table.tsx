/** One side of the table: each player with both numbers, and a bar from the middle. */
import type { JSX } from "preact";

import { PlayerCell } from "../ui/PlayerPic";
import { teamWash } from "../ui/team-colors";
import type { TouchdownLineOut } from "./load";
import { markOf, type Rosters } from "./mine";

export function Table(props: {
  readonly id: string;
  readonly title: string;
  readonly side: "more" | "fewer";
  readonly rows: readonly TouchdownLineOut[];
  /** The biggest difference on either side: the bars' full length. */
  readonly most: number;
  readonly rosters: Rosters | null;
}): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby={props.id}>
      <h2 id={props.id}>{props.title}</h2>
      {props.rows.length === 0 ? (
        <p class="otl-note">Nobody here.</p>
      ) : (
        <ul class="ot-td-list">
          {props.rows.map((row) => (
            <Line key={row.playerId} row={row} {...props} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Line(props: {
  readonly row: TouchdownLineOut;
  readonly side: "more" | "fewer";
  readonly most: number;
  readonly rosters: Rosters | null;
}): JSX.Element {
  const { row, side } = props;
  const mark = markOf(props.rosters, row.playerId);
  const by = Math.abs(row.difference).toFixed(1);
  const long = props.most > 0 ? (Math.abs(row.difference) / props.most) * 50 : 0;
  return (
    <li style={{ "--team": teamWash(row.team) }}>
      <PlayerCell source="sleeper" player={row}>
        {mark !== null && <span class="ot-td-mark">{mark}</span>}
      </PlayerCell>
      <span class="ot-td-by">
        {by}
        <small>{side}</small>
      </span>
      <span class="ot-td-bar" data-side={side} aria-hidden="true">
        <i style={{ width: `${long.toFixed(1)}%` }} />
      </span>
      <p>
        {`${row.touchdowns} touchdown${row.touchdowns === 1 ? "" : "s"}, ${row.expected.toFixed(1)} expected, in ${row.games} games. ${row.points.toFixed(1)} points, ${row.expectedPoints.toFixed(1)} expected.`}
      </p>
    </li>
  );
}
