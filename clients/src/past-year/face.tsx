/** The faces of a past year's players: their numbers here are nflverse's, the pictures are
 * under Sleeper's. A man without one keeps his letters. */
import type { JSX } from "preact";

import type { PastYearBoard, PastYearPlayer } from "../core/api.gen";
import { PlayerPic, type PicPlayer, type PicSize } from "../ui/PlayerPic";

export const asPic = (p: PastYearPlayer): PicPlayer => ({
  playerId: p.face ?? p.id,
  name: p.name,
  position: p.position,
  team: p.club,
});

/** A drafted man's picture, found by his number on the board he was drafted from. */
export function Face(props: {
  readonly board: PastYearBoard;
  readonly player: string;
  readonly size: PicSize;
}): JSX.Element | null {
  const man = props.board.players.find((p) => p.id === props.player);
  return man === undefined ? null : (
    <PlayerPic player={asPic(man)} source="sleeper" size={props.size} />
  );
}
