/** An answer that is only out of date, not broken: plain words and a quiet button, no red.
 * Without `onAgain` it is a plain notice with no button. A league whose season is `over`
 * gets the off-season page instead, where there is one (off-season.ts). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { Empty } from "../site/Empty";
import { Instead } from "../site/instead";
import { EspnAgain, espnOldOf } from "./EspnAgain";
import { OffSeasonContext } from "./off-season";
import { NO_MATCHUPS_START, NO_PLAYOFFS_START } from "./season-over";

export function Stale(props: {
  readonly message: string;
  readonly onAgain?: (() => void) | undefined;
  readonly over?: boolean | undefined;
  /** The ESPN league, for the button that opens it there. */
  readonly leagueId?: string | null | undefined;
}): JSX.Element {
  const page = useContext(OffSeasonContext);
  const calm = useContext(Instead)?.(props.message) ?? null;
  if (props.over === true && page !== null) return page(props.message);
  if (calm !== null) return calm;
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
