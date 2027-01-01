/** A player's name on the sheet: it opens his view. Plain text for a player only another
 * site knows, and on paper (styles.ts). */
import type { JSX } from "preact";

import { bareId } from "../core/player-id";
import { TapName } from "../player/Tap";

export function SheetName(props: {
  readonly id: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}): JSX.Element {
  const id = bareId(props.id);
  return (
    <TapName
      player={{
        playerId: id.includes(":") ? "" : id,
        name: props.name,
        position: props.position,
        team: props.team,
      }}
    />
  );
}
