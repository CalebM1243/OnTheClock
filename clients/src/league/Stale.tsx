/** An answer that is only out of date, not broken: plain words and a quiet button, no red. */
import type { JSX } from "preact";

export function Stale(props: {
  readonly message: string;
  readonly onAgain: () => void;
}): JSX.Element {
  return (
    <div class="ots-status otl-stale">
      <p>{props.message}</p>
      <button type="button" class="ot-btn" onClick={props.onAgain}>
        Look again
      </button>
    </div>
  );
}
