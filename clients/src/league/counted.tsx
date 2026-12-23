import type { JSX } from "preact";

/** Why the advice doesn't use the number shown: a doubtful player counts for less. */
export function Counted(props: {
  readonly player: {
    readonly projected: number;
    readonly counted?: number | null;
    readonly injury: string | null;
  };
  /** False when the tag is already printed beside the name, so it isn't said twice. */
  readonly tag?: boolean;
}): JSX.Element | null {
  const { projected, counted, injury } = props.player;
  if (counted === undefined || counted === null) return null;
  return (
    <span class="otl-hurt">
      {" "}
      ({projected.toFixed(1)}, counted as {counted.toFixed(1)}
      {injury === null || props.tag === false ? "" : `: ${injury}`})
    </span>
  );
}
