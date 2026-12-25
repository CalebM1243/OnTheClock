/** What the Trades tab's views share: a trade as two short lists of faces with an arrow
 * between them, and the number that picks a team's color. */
import type { JSX } from "preact";

import type { TradePlayerOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import type { PicSize } from "../ui/PlayerPic";
import { Pic } from "./pics";

/** The team's number in its league: both sites number teams from 1. */
export function teamNumber(teamId: string): number {
  const n = Number(teamId);
  return Number.isFinite(n) ? n : 1;
}

export function names(players: readonly TradePlayerOut[], joiner = " and "): string {
  return players.length === 0 ? "nothing" : players.map((p) => p.name).join(joiner);
}

/** Position, team and what he is out with, under or beside a name. */
export function Meta(props: {
  readonly player: TradePlayerOut;
  readonly reserve?: boolean;
}): JSX.Element {
  const { player: p } = props;
  return (
    <span class="op-meta">
      {p.position !== null && (
        <span class="op-pos" data-pos={p.position}>
          {p.position}
        </span>
      )}{" "}
      {p.team !== null && <span>{p.team}</span>}{" "}
      {props.reserve === true && p.injury !== "IR" && <span class="otl-hurt">IR</span>}{" "}
      {p.injury !== null && <span class="otl-hurt">{p.injury}</span>}
    </span>
  );
}

/** Faces with names under one another. */
export function Faces(props: {
  readonly players: readonly TradePlayerOut[];
  readonly size?: PicSize;
}): JSX.Element {
  if (props.players.length === 0) return <span class="otl-team-sub">Nothing</span>;
  return (
    <ul class="otl-tfaces">
      {props.players.map((p) => (
        <li key={p.playerId}>
          <Pic player={p} size={props.size ?? "m"} />
          <span class="otl-tface-words">
            <strong>{p.name}</strong> <Meta player={p} />
          </span>
        </li>
      ))}
    </ul>
  );
}

/** What you give, an arrow, what you get. */
export function Swap(props: {
  readonly gives: readonly TradePlayerOut[];
  readonly gets: readonly TradePlayerOut[];
}): JSX.Element {
  return (
    <div class="otl-swapline">
      <div>
        <span class="otl-kicker">You give</span> <Faces players={props.gives} />
      </div>
      <span class="otl-swap-mark" aria-hidden="true">
        <Icon name="arrow-left-right" />
      </span>
      <div>
        <span class="otl-kicker">You get</span> <Faces players={props.gets} />
      </div>
    </div>
  );
}
