import type { JSX } from "preact";

interface Doubtful {
  readonly projected: number;
  readonly counted?: number | null;
  readonly injury: string | null;
}

/** The number the advice uses: what a doubtful player counts for, else his projection.
 * Showing it as the main number keeps "sit 16.7, start 10.4" from looking like a mistake. */
export function shownPoints(player: Doubtful): number {
  return player.counted ?? player.projected;
}

/** What he scores if he plays, beside the number the advice uses. */
export function Counted(props: {
  readonly player: Doubtful;
  /** False when the tag is already printed beside the name, so it isn't said twice. */
  readonly tag?: boolean;
  /** True where no main number stands beside it (a card): say what he counts for too. */
  readonly main?: boolean;
}): JSX.Element | null {
  const { projected, counted, injury } = props.player;
  if (counted === undefined || counted === null) return null;
  const plays = `${projected.toFixed(1)} if he plays`;
  const text = props.main === true ? `${counted.toFixed(1)} this week, ${plays}` : plays;
  return (
    <span class="otl-hurt">
      {" "}
      ({injury === null || props.tag === false ? text : `${injury}, ${text}`})
    </span>
  );
}
