/** The chart's rows: a player, his value, his week, and the two sides he can go on. */
import type { JSX } from "preact";

import type { ChartPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { changeWords, signed } from "./load";

export type Side = "give" | "get";
const SIDES: readonly (readonly [Side, string])[] = [
  ["give", "Give"],
  ["get", "Get"],
];

export interface RowProps {
  readonly sideOf: (id: string) => Side | null;
  readonly full: Readonly<Record<Side, boolean>>;
  readonly onPut: (player: ChartPlayer, side: Side) => void;
}

function Change(props: { readonly change: number | null }): JSX.Element | null {
  const { change } = props;
  if (change === null) return null;
  const way = change > 0 ? "up" : change < 0 ? "down" : "same";
  return (
    <small class="ottb-change" data-way={way}>
      <span aria-hidden="true">{signed(change)}</span>
      <span class="ot-sr">{changeWords(change)}</span>
    </small>
  );
}

function Row(props: RowProps & { readonly player: ChartPlayer }): JSX.Element {
  const { player } = props;
  const on = props.sideOf(player.playerId);
  return (
    <li class="ottb-row" data-mine={player.mine ? "true" : undefined}>
      {/* The picture is the button; its press covers the name beside it too. */}
      <PlayerCell
        source="sleeper"
        player={player}
        class="ottb-who ot-taps"
        pic={<Tap player={player} pic={<PlayerPic source="sleeper" player={player} />} />}
      >
        {player.mine && <span class="ottb-mine">Yours</span>}
      </PlayerCell>
      <span class="ottb-value">
        <strong>{player.value}</strong>
        <Change change={player.change} />
      </span>
      <span class="ottb-put">
        {SIDES.map(([side, word]) => (
          <button
            key={side}
            type="button"
            class="ottb-side"
            aria-pressed={on === side}
            aria-label={`${word} ${player.name}`}
            disabled={on !== side && props.full[side]}
            onClick={() => props.onPut(player, side)}
          >
            {word}
          </button>
        ))}
      </span>
    </li>
  );
}

export function Rows(props: RowProps & { readonly players: readonly ChartPlayer[] }): JSX.Element {
  return (
    <ol class="ottb-rows">
      {props.players.map((p) => (
        <Row key={p.playerId} {...props} player={p} />
      ))}
    </ol>
  );
}
