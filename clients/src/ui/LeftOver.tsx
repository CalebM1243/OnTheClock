/** "Nobody took" (issue #2380): ten of the players left when the draft ended, by position,
 * with the rest behind "Show all". A name opens the player where the page can. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { LEFT_NOTE, type LeftRow } from "../core/left-over";
import type { PicPlayer } from "./PlayerPic";

const FIRST = 10;

interface Props {
  /** Its heading's level: under a card's own title it is an `h3`. */
  readonly heading?: "h2" | "h3";
  readonly rows: readonly LeftRow[];
  readonly face: (player: PicPlayer) => JSX.Element;
  /** His name, as a way into his details where the page has one. */
  readonly name?: (player: PicPlayer) => JSX.Element;
  /** A club's bye week, where the page knows it. */
  readonly bye?: (team: string | null) => number | null;
}

export function LeftOver(props: Props): JSX.Element | null {
  const [position, setPosition] = useState<string | null>(null);
  const Heading = props.heading ?? "h2";
  const [all, setAll] = useState(false);
  if (props.rows.length === 0) return null;
  const positions = [...new Set(props.rows.map((row) => row.position))];
  const found = props.rows.filter((row) => position === null || row.position === position);
  const shown = all ? found : found.slice(0, FIRST);
  return (
    <section class="otl-left" aria-label="Nobody took">
      <Heading>Nobody took</Heading>
      {positions.length < 2 ? null : (
        <div class="otl-left-pos" role="group" aria-label="Position">
          {[null, ...positions].map((one) => (
            <button
              key={one ?? "all"}
              type="button"
              aria-pressed={position === one ? "true" : "false"}
              onClick={() => setPosition(one)}
            >
              {one ?? "All"}
            </button>
          ))}
        </div>
      )}
      <ol>
        {shown.map((row) => (
          <Row key={row.id} row={row} from={props} />
        ))}
      </ol>
      {!all && found.length > FIRST ? (
        <button type="button" class="otl-left-more" onClick={() => setAll(true)}>
          Show all
        </button>
      ) : null}
      <p class="otl-left-note">{LEFT_NOTE}</p>
    </section>
  );
}

function Row(props: { readonly row: LeftRow; readonly from: Props }): JSX.Element {
  const { row, from } = props;
  const week = from.bye?.(row.team) ?? null;
  const player = { playerId: row.id, name: row.name, position: row.position, team: row.team };
  const sub = [
    row.position,
    row.team,
    week === null ? null : `bye week ${week}`,
    row.injury,
    row.line,
  ].filter((part) => part !== null);
  return (
    <li>
      <span>{from.face(player)}</span>
      <span class="otl-left-name">{from.name?.(player) ?? row.name}</span>
      <span class="otl-left-points">{row.points}</span>
      <span class="otl-left-sub">{sub.join(" · ")}</span>
    </li>
  );
}
