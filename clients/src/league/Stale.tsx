/** An answer that is only out of date, not broken: plain words and a quiet button, no red.
 * Without `onAgain` (a league whose season is over) it is a plain notice with no button. */
import type { JSX } from "preact";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: (() => void) | undefined;
}): JSX.Element {
  return (
    <div class="ots-status otl-stale">
      <p>{props.message}</p>
      {props.onAgain !== undefined && (
        <button type="button" class="ot-btn" onClick={props.onAgain}>
          Look again
        </button>
      )}
    </div>
  );
}
