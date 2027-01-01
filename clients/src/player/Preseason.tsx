/** A player's summer under his practice line (issue #2710), from the first preseason game
 * until week 1. Counts only; a tap opens the preseason page. */
import type { JSX } from "preact";

import type { PreseasonBrief } from "../core/api.gen";

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

export function preseasonWords(brief: PreseasonBrief): string {
  const { games, started, snaps, targets, carries } = brief;
  return [
    `started ${started} of ${games}`,
    snaps === null ? "snaps unknown" : count(snaps, "snap", "snaps"),
    ...(targets > 0 ? [count(targets, "target", "targets")] : []),
    ...(carries > 0 ? [count(carries, "carry", "carries")] : []),
  ].join(", ");
}

export function Preseason(props: {
  readonly brief: PreseasonBrief | undefined;
}): JSX.Element | null {
  if (props.brief === undefined) return null;
  return (
    <p class="otv-practice">
      <a href="/app/preseason/">Preseason: {preseasonWords(props.brief)}</a>
    </p>
  );
}
