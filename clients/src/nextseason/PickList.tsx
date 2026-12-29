/** The list itself, in rounds of twelve. A round is counted over all positions, so a
 * filtered list still says which round each man goes in. */
import type { JSX } from "preact";

import type { EarlyPicksOut, EarlyPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { change, finish, lastPick, pick, roundOf } from "./words";

function rounds(players: readonly EarlyPlayer[]): [number, EarlyPlayer[]][] {
  const out = new Map<number, EarlyPlayer[]>();
  for (const player of players) {
    const round = roundOf(player.place);
    out.set(round, [...(out.get(round) ?? []), player]);
  }
  return [...out];
}

export function PickList(props: {
  readonly players: readonly EarlyPlayer[];
  readonly picks: EarlyPicksOut;
  readonly yours: ReadonlySet<string>;
}): JSX.Element {
  if (props.players.length === 0) {
    return <p class="ots-meaning">Nobody at this position is in the first 200 yet.</p>;
  }
  return (
    <div class="otns-rounds">
      {rounds(props.players).map(([round, players]) => (
        <section key={round} class="ots-card otns-round">
          <h2>Round {round}</h2>
          <ol class="otns-list">
            {players.map((player) => (
              <Row
                key={player.playerId}
                player={player}
                season={props.picks.lastSeason}
                since={props.picks.since}
                yours={props.yours.has(player.playerId)}
              />
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}

function Row(props: {
  readonly player: EarlyPlayer;
  readonly season: string;
  readonly since: string | null;
  readonly yours: boolean;
}): JSX.Element {
  const { player, season } = props;
  const moved = player.weekChange === null ? null : change(player.weekChange);
  return (
    <li class="ot-taps" data-yours={props.yours}>
      <span class="otns-place">{player.place}</span>
      <Tap player={player} />
      <span class="otns-who">
        <span class="otns-name">
          {player.name}
          {props.yours && <em class="otns-yours">Yours</em>}
        </span>
        <PlayerMeta
          player={{ position: player.position, team: player.team ?? "no club" }}
          notes={[player.age === null ? null : `age ${player.age}`]}
        />
        <small>
          {lastPick(player, season)} · {finish(player, season)}
        </small>
      </span>
      <span class="otns-nums">
        <strong>
          <span class="ot-sr">Average pick </span>
          {pick(player.averagePick)}
        </strong>
        {moved !== null && props.since !== null && (
          <small data-way={moved.way}>
            <span aria-hidden="true">{moved.mark}</span>
            <span class="ot-sr">{moved.said}</span>
          </small>
        )}
      </span>
    </li>
  );
}
