/** The pictures beside a graded move: up to three players, then "+N". */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import type { CardPlayerOut } from "../core/api.gen";
import { Pic } from "./pics";

const MAX_SHOWN = 3;

/** One player's picture. `player` is left out by a server from before it sent one. */
export function Face(props: {
  readonly name: string;
  readonly player: CardPlayerOut | undefined;
  /** It opens his player view: not where the picture sits inside another button. */
  readonly opens?: boolean;
}): JSX.Element {
  const player = {
    playerId: props.player?.playerId ?? "",
    name: props.name,
    position: props.player?.position ?? null,
    team: props.player?.team ?? null,
  };
  return (
    <span class="otl-avatar">
      {props.opens === true ? <Tap player={player} /> : <Pic player={player} />}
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
