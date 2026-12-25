/** In a tab's place when the league isn't there: say so, and lead back to one that works.
 * On ESPN it only means that this account has no read of it yet. */
import type { JSX } from "preact";

import { AgainButton } from "../site/AgainButton";
import { ALERT, Mark } from "../site/Problem";

export function GoneLeague(props: {
  /** The name of the league before, "" when not known; null: there is none. */
  readonly back: string | null;
  readonly espn: boolean;
  readonly onBack: () => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { back } = props;
  return (
    <div class="ots-problem" role="alert">
      <Mark d={ALERT} size={40} />
      <h2 class="ots-problem-title">
        {props.espn ? "We haven't read this league yet" : "This league isn't here any more"}
      </h2>
      <p>
        {props.espn
          ? "Open it on ESPN once on a computer where the Handcuff extension is signed in."
          : "It was deleted, your team is no longer in it, or your Sleeper username changed."}
      </p>
      <button type="button" class="ot-btn" data-kind="primary" onClick={props.onBack}>
        {back === null ? "Choose a league" : `Back to ${back === "" ? "your league" : back}`}
      </button>
      <AgainButton what="league" kind="quiet" onClick={props.onRetry} />
    </div>
  );
}
