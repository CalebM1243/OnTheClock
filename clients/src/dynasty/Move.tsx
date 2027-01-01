/** How a player moved on the list, in the board's words and signs: "↑ Up 6". */
import type { JSX } from "preact";

import type { DynastyValuedPlayer } from "../core/api.gen";

/** A move of fewer places than this is left unsaid. */
export const LEAST_PLACES = 3;

export function Move(props: { readonly player: DynastyValuedPlayer }): JSX.Element | null {
  const { change } = props.player;
  if (change === undefined) return null;
  if (change.new === true) return <span class="otdy-move">New</span>;
  const places = change.places ?? 0;
  if (Math.abs(places) < LEAST_PLACES) return null;
  const up = places > 0;
  return (
    <span class={`otdy-move ${up ? "otdy-rise" : "otdy-fall"}`}>
      <span aria-hidden="true">{up ? "↑ " : "↓ "}</span>
      <span class="otdy-word">{up ? "Up " : "Down "}</span>
      {Math.abs(places)}
    </span>
  );
}
