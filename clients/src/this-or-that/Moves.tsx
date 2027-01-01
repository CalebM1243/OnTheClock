/** The new order as rows: place, picture, name, position, club, and how far he moved. */
import type { JSX } from "preact";

import type { BoardPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import type { Change } from "./model";

export const movedWords = (count: number): string =>
  count === 0 ? "Nobody moved" : `${count} player${count === 1 ? "" : "s"} moved`;

function Arrow({ change }: { readonly change: Change }): JSX.Element {
  const up = change.to < change.from;
  const places = Math.abs(change.from - change.to);
  return (
    <span class="ott-move" data-up={up}>
      <span aria-hidden="true">{`${up ? "▲" : "▼"}${places}`}</span>
      <span class="ot-sr">{`${up ? "up" : "down"} ${places} from ${change.from}`}</span>
    </span>
  );
}

function Row(props: {
  readonly player: BoardPlayer;
  readonly place: number;
  readonly change: Change | undefined;
}): JSX.Element {
  const { player, place, change } = props;
  return (
    <li class="ot-taps" value={place} style={{ "--team": teamWash(player.team) }}>
      <span class="ott-place" aria-hidden="true">
        {place}
      </span>
      <Tap player={player} />
      <span class="ott-who">
        <span class="ott-name">{player.name}</span>
        <span class="ott-meta">
          <span class="ot-pos" data-pos={player.position ?? ""}>
            {player.position ?? "?"}
          </span>
          {player.team ?? "No team"}
        </span>
      </span>
      {change !== undefined && <Arrow change={change} />}
    </li>
  );
}

/** The whole `order` with an arrow by everyone who moved, or only those in `only`. */
export function Moves(props: {
  readonly order: readonly string[];
  readonly moved: readonly Change[];
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly all?: boolean;
}): JSX.Element {
  const by = new Map(props.moved.map((c) => [c.playerId, c]));
  const shown = props.order.filter((id) => props.all === true || by.has(id));
  return (
    <ol class="ott-list">
      {shown.map((id) => (
        <Row
          key={id}
          player={props.players.get(id) as BoardPlayer}
          place={props.order.indexOf(id) + 1}
          change={by.get(id)}
        />
      ))}
    </ol>
  );
}
