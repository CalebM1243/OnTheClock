/** An answer that is only out of date, not broken: plain words and a quiet button, no red.
 * Without `onAgain` it is a plain notice with no button. A league whose season is `over`
 * gets the off-season page instead, where there is one (off-season.ts). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { EspnAgain, espnOldOf } from "./EspnAgain";
import { OffSeasonContext } from "./off-season";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: (() => void) | undefined;
  readonly over?: boolean | undefined;
  /** The ESPN league, for the button that opens it there. */
  readonly leagueId?: string | null | undefined;
}): JSX.Element {
  const page = useContext(OffSeasonContext);
  if (props.over === true && page !== null) return page(props.message);
  const old = espnOldOf(props.message);
  if (old !== null) {
    return (
      <EspnAgain
        why={old}
        leagueId={props.leagueId ?? null}
        onAgain={props.onAgain ?? (() => location.reload())}
      />
    );
  }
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
