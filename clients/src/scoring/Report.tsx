/** Who the league's settings move, and by how much. */
import type { JSX } from "preact";

import { ordinal } from "../core/ordinal";
import { Tap } from "../player/Tap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { headline, PLURALS, type Changes, type Move } from "./changes";
import { placesText } from "./words";

function Row(props: { readonly move: Move }): JSX.Element {
  const { player, here, usual } = props.move;
  const picked = player.adp === null ? "" : `, usually picked ${ordinal(Math.round(player.adp))}`;
  return (
    <li class="ot-taps">
      <Tap player={player} />
      <span class="osg-who">
        <strong>{player.name}</strong>
        <PlayerMeta player={player} short />
        <span class="osg-note">
          {ordinal(here)} here, {ordinal(usual)} usually{picked}
        </span>
      </span>
    </li>
  );
}

function Moved(props: {
  readonly id: string;
  readonly title: string;
  readonly way: "more" | "less";
  readonly moves: readonly Move[];
}): JSX.Element {
  const lead = headline(props.moves, props.way);
  return (
    <section class="ots-card osg-card" aria-labelledby={props.id}>
      <h2 id={props.id}>{props.title}</h2>
      {lead !== null && <p>{lead}</p>}
      {props.moves.length === 0 ? (
        <p class="osg-note">Nobody early on the list moves much.</p>
      ) : (
        <ol>
          {props.moves.map((move) => (
            <Row key={move.player.playerId} move={move} />
          ))}
        </ol>
      )}
    </section>
  );
}

export function Report(props: { readonly changes: Changes }): JSX.Element {
  const { up, down, positions } = props.changes;
  return (
    <>
      <Moved id="osg-up" title="Worth more here" way="more" moves={up} />
      <Moved id="osg-down" title="Worth less here" way="less" moves={down} />
      <section class="ots-card osg-card" aria-labelledby="osg-positions-title">
        <h2 id="osg-positions-title">By position</h2>
        <p class="osg-note">Average change among the first 100 players.</p>
        <ul class="osg-positions">
          {positions.map((p) => (
            <li key={p.position}>
              <span>{PLURALS[p.position]}</span>
              <b>{placesText(p.places)}</b>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
