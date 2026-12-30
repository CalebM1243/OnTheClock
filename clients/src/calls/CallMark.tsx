/** The mark on a player whose numbers count the person's own call: never one of them
 * without the other (#3111). */
import type { JSX } from "preact";

import { bothPoints, callWords, type Called } from "./calls";

/** On a row with room for both numbers. */
export function CallBadge({ player }: { readonly player: Called }): JSX.Element | null {
  if (player.call === undefined) return null;
  return (
    <span class="otb-badge otb-call" title={callWords(player.call)}>
      <span aria-hidden="true">◆ </span>
      <span class="otb-callword">Yours: </span>
      {bothPoints(player)}
      <span class="otb-sr"> points</span>
    </span>
  );
}

/** On a short line: the mark, with the numbers for a mouse and a screen reader. */
export function CallMark({ player }: { readonly player: Called }): JSX.Element | null {
  if (player.call === undefined) return null;
  const words = `Your call: ${bothPoints(player)} points`;
  return (
    <span class="otb-callmark" role="img" aria-label={words} title={words}>
      ◆
    </span>
  );
}
