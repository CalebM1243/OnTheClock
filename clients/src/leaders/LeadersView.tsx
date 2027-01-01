/** A week's best team, then the leaders at each position. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { LeaderOut, WeekLeadersOut } from "../core/api.gen";
import { shortSlot } from "../league/slot-name";
import { useShort } from "../league/two-columns";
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
      <Positions positions={leaders.positions} />
    </>
  );
}

/** The leaders at each position. On a phone one position is shown at a time, chosen by a
 * button, so the page isn't ten screens long. */
function Positions({ positions }: Pick<WeekLeadersOut, "positions">): JSX.Element {
  const narrow = useShort();
  const [picked, setPicked] = useState<string | null>(null);
  const one = positions.find((p) => p.position === picked) ?? positions[0];
  const shown = !narrow ? positions : one === undefined ? [] : [one];
  return (
    <>
      {narrow && (
        <div class="ot-chips" role="group" aria-label="Position">
          {positions.map(({ position }) => (
            <button
              key={position}
              type="button"
              aria-pressed={position === one?.position}
              onClick={() => setPicked(position)}
            >
              {NAMES[position] ?? position}
            </button>
          ))}
        </div>
      )}
      {shown.map(({ position, players }) => (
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
