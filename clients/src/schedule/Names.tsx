/** Your players of one club; each name opens the player view. */
import type { JSX } from "preact";

import type { TradePlayerOut } from "../core/api.gen";
import { TapName } from "../player/Tap";

export function Names(props: {
  readonly players: readonly TradePlayerOut[] | undefined;
}): JSX.Element | null {
  if (props.players === undefined) return null;
  return (
    <span class="ons-mine">
      {props.players.map((player, i) => (
        <span key={player.playerId}>
          {i > 0 ? ", " : ""}
          <TapName player={player} />
        </span>
      ))}
    </span>
  );
}
