/** An answer that is only out of date, not broken: plain words and a quiet button, no red. */
import type { JSX } from "preact";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: () => void;
  /** Nothing to do but wait (the season hasn't started): no button. */
  readonly waiting?: boolean;
}): JSX.Element {
  return (
    <div class="ots-status otl-stale">
      <p>{props.message}</p>
      {props.waiting === true || props.onAgain === undefined ? null : (
        <button type="button" class="ot-btn" onClick={props.onAgain}>
          Look again
        </button>
      )}
    </div>
  );
}
