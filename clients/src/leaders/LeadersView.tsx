/** A week's best team, then the leaders at each position. */
import type { JSX } from "preact";

import type { LeaderOut, WeekLeadersOut } from "../core/api.gen";
import { shortSlot } from "../league/slot-name";
import { Tap, TapName } from "../player/Tap";
import { comparison, holder, NAMES, points, under } from "./words";

function Row(props: {
  readonly lead: string;
  readonly player: LeaderOut | null;
  readonly line?: boolean;
}): JSX.Element {
  const { lead, player } = props;
  if (player === null) {
    return (
      <li class="onl-row">
        <span class="onl-lead">{lead}</span>
        <span class="onl-who">Nobody</span>
      </li>
    );
  }
  const who = holder(player);
  return (
    <li class="onl-row ot-taps">
      <span class="onl-face">
        <span class="onl-lead">{lead}</span>
        <Tap player={player} />
      </span>
      <span class="onl-who">
        <span class="ot-keep">
          <TapName player={player} />
        </span>
        <span class="onl-under">
          <small>
            <span class="op-pos" data-pos={player.position}>
              {player.position}
            </span>{" "}
            {under(player)}
          </small>
          {who !== "" && (
            <small class="onl-holder ot-cut" data-status={player.status} title={who}>
              {who}
            </small>
          )}
        </span>
        {props.line === true && player.line !== null && <small>{player.line}</small>}
      </span>
      <b class="onl-end">{points(player.points)}</b>
    </li>
  );
}

function BestTeam({ leaders }: { readonly leaders: WeekLeadersOut }): JSX.Element {
  const said = comparison(leaders);
  return (
    <section class="ots-card onl-card" aria-labelledby="onl-best">
      <h2 id="onl-best">The best team{leaders.soFar ? " so far" : ""}</h2>
      <ol class="onl-list">
        {leaders.best.map((seat, i) => (
          <Row key={i} lead={shortSlot(seat.slot)} player={seat.player} />
        ))}
      </ol>
      <p class="onl-total">
        <span>Total</span> <b>{points(leaders.total)}</b>
      </p>
      {said !== null && <p class="onl-said">{said}</p>}
    </section>
  );
}

export function LeadersView({ leaders }: { readonly leaders: WeekLeadersOut }): JSX.Element {
  return (
    <>
      <BestTeam leaders={leaders} />
      {leaders.positions.map(({ position, players }) => (
        <section class="ots-card onl-card" key={position} aria-labelledby={`onl-${position}`}>
          <h2 id={`onl-${position}`}>{NAMES[position] ?? position}</h2>
          <ol class="onl-list">
            {players.map((player, i) => (
              <Row key={player.playerId} lead={String(i + 1)} player={player} line />
            ))}
          </ol>
        </section>
      ))}
    </>
  );
}
