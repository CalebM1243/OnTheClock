import type { ComponentChildren, JSX } from "preact";

import { StatusTag } from "./StatusTag";

/** The line that goes with a player's name, always in this order: position, club, injury tag.
 * What else there is to say follows, on a line of its own when there is a tag. */
export function PlayerMeta(props: {
  readonly player: {
    readonly position?: string | null;
    readonly team?: string | null;
    readonly injury?: string | null;
  };
  /** Other short tags, after his status. */
  readonly marks?: ComponentChildren;
  /** His points, and what else to say about him. */
  readonly notes?: readonly (ComponentChildren | null)[];
}): JSX.Element {
  const { position, team, injury } = props.player;
  const notes = (props.notes ?? []).filter((note) => note !== null && note !== false);
  return (
    <span class="op-meta">
      {position && (
        <span class="op-pos" data-pos={position}>
          {position}
        </span>
      )}{" "}
      {team && <span>{team}</span>} {injury && <StatusTag status={injury} />} {props.marks}
      {injury && notes.length > 0 && <span class="op-turn" />}
      {notes.map((note, i) => (
        <span key={i}> {note}</span>
      ))}
    </span>
  );
}
