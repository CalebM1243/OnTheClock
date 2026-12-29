/** Who moved, with where from and where to. */
import type { JSX } from "preact";

import type { BoardPlayer } from "../core/api.gen";
import type { Change } from "./model";

export const movedWords = (count: number): string =>
  count === 0 ? "Nobody moved" : `${count} player${count === 1 ? "" : "s"} moved`;

function Arrow({ change }: { readonly change: Change }): JSX.Element {
  const up = change.to < change.from;
  return (
    <span class="ott-move" data-up={up}>
      <span aria-hidden="true">{up ? "▲" : "▼"}</span>
      <span class="ot-sr">{up ? "up" : "down"}</span> {change.from} to {change.to}
    </span>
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
      {shown.map((id) => {
        const change = by.get(id);
        return (
          <li key={id} value={props.order.indexOf(id) + 1}>
            <span class="ott-name">{props.players.get(id)?.name}</span>
            {change !== undefined && <Arrow change={change} />}
          </li>
        );
      })}
    </ol>
  );
}
