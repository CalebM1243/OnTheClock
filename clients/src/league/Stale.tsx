/** An answer that is only out of date, not broken: plain words and a quiet button, no red.
 * Without `onAgain` it is a plain notice with no button. A league whose season is `over`
 * gets the off-season page instead, where there is one (off-season.ts). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { OffSeasonContext } from "./off-season";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: (() => void) | undefined;
  readonly over?: boolean | undefined;
}): JSX.Element {
  const page = useContext(OffSeasonContext);
  if (props.over === true && page !== null) return page(props.message);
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
