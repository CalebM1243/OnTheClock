/** An answer that is only out of date, not broken: plain words and a quiet button, no red.
 * Without `onAgain` (a league whose season is over) it is a plain notice with no button. */
import type { JSX } from "preact";
import { Empty } from "../site/Empty";
import { NO_MATCHUPS_START, NO_PLAYOFFS_START } from "./season-over";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: (() => void) | undefined;
}): JSX.Element {
  if (props.message.startsWith(NO_MATCHUPS_START))
    return <Empty heading="No weekly matchups">{props.message}</Empty>;
  if (props.message.startsWith(NO_PLAYOFFS_START))
    return <Empty heading="No playoffs">{props.message}</Empty>;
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
