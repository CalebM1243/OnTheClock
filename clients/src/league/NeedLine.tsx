/** What a side still needs, under the score (issue #2873): the names open the players, and
 * one man alone has his face beside the line. */
import type { JSX } from "preact";

import type { LineupNameOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { Tap, TapName } from "../player/Tap";
import type { Need } from "./need";
import { Pic } from "./pics";

const asPlayer = (p: LineupNameOut) => ({
  playerId: p.playerId ?? "",
  name: p.name,
  position: p.position,
  team: p.team ?? null,
});

function Named({ player }: { readonly player: LineupNameOut }): JSX.Element {
  const words = shortName(player.name, player.position).replaceAll(" ", "\u00a0");
  return <TapName player={asPlayer(player)}>{words}</TapName>;
}

/** "A", "A and B", "A, B and C". */
function Names({ players }: { readonly players: readonly LineupNameOut[] }): JSX.Element {
  return (
    <>
      {players.map((player, i) => (
        <span key={player.playerId ?? player.name}>
          {i > 0 && (i === players.length - 1 ? " and " : ", ")}
          <Named player={player} />
        </span>
      ))}
    </>
  );
}

export function NeedLine({ need }: { readonly need: Need }): JSX.Element {
  return (
    <div class="otl-need otl-left" data-names data-one={need.one !== null || undefined}>
      {need.one !== null && (
        <Tap alone player={asPlayer(need.one)} pic={<Pic player={asPlayer(need.one)} />} />
      )}
      <p class="otl-note">
        <strong>
          {need.said.map((part, i) =>
            typeof part === "string" ? part : <Names key={i} players={part} />,
          )}
        </strong>
        {need.counted !== null && <span> {need.counted}</span>}
      </p>
    </div>
  );
}
