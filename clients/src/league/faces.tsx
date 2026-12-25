/** The pictures beside a graded move: up to three players, then "+N". */
import type { JSX } from "preact";

import type { CardPlayerOut } from "../core/api.gen";
import { Pic } from "./pics";

const MAX_SHOWN = 3;

/** One player's picture. `player` is left out by a server from before it sent one. */
export function Face(props: {
  readonly name: string;
  readonly player: CardPlayerOut | undefined;
}): JSX.Element {
  const { player } = props;
  return (
    <span class="otl-avatar">
      <Pic
        player={{
          playerId: player?.playerId ?? "",
          name: props.name,
          position: player?.position ?? null,
          team: player?.team ?? null,
        }}
      />
    </span>
  );
}

export function Faces(props: {
  readonly names: readonly string[];
  readonly players: readonly CardPlayerOut[] | undefined;
}): JSX.Element | null {
  const { names, players } = props;
  if (names.length === 0) return null;
  const extra = names.length - MAX_SHOWN;
  return (
    <span class="otl-avatars">
      {names.slice(0, MAX_SHOWN).map((name, i) => (
        <Face key={`${name}-${i}`} name={name} player={players?.[i]} />
      ))}
      {extra > 0 && (
        <span class="otl-avatar otl-avatar-text" aria-hidden="true">
          +{extra}
        </span>
      )}
    </span>
  );
}
