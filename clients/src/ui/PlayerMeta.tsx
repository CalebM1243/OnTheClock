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
  /** Whom he plays, standing where his club does (league/Meets.tsx). */
  readonly meets?: ComponentChildren;
  /** Under a face: the few-letter status, and no line of its own for what follows. */
  readonly short?: boolean;
  /** What is said to do with him, where that stands beside this line (StatusTag). */
  readonly beside?: unknown;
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
      {props.meets ?? (team && <span>{team}</span>)}{" "}
      {injury && <StatusTag status={injury} short={props.short} beside={props.beside} />}{" "}
      {props.marks}
      {injury && !props.short && notes.length > 0 && <span class="op-turn" />}
      {notes.map((note, i) => (
        <span key={i}> {note}</span>
      ))}
    </span>
  );
}
