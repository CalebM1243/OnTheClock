/** An ESPN league the server has never read: how to get it here (Waivers, Sunday on the TV,
 * Defenses and kickers). Asking again can't help until the extension has sent it. */
import type { JSX } from "preact";

import { GetExtension, useHasExtension } from "../ui/GetExtension";
import { chosenEspnLeague } from "./espn-choice";
import { espnLeagueWasKnown, EXPIRED_VISIT } from "./load";
import { Stale } from "./Stale";

/** Where the league was named: true too for a deleted or mistyped one. */
export const UNREAD_HEADING = "We haven't read this league yet";

export function NoEspnLeague(props: {
  readonly onRetry: () => void;
  readonly storage: { getItem(key: string): string | null };
  readonly token: string;
  readonly heading?: string;
}): JSX.Element {
  const { storage, token, onRetry } = props;
  const has = useHasExtension();
  // A page that names itself has its own answer for a read that ran out (a 410), so here none
  // was ever kept: a league that drafted days ago is not "over a week" old.
  if (props.heading === undefined && espnLeagueWasKnown(storage, token)) {
    return <Stale message={EXPIRED_VISIT} leagueId={chosenEspnLeague(storage)} onAgain={onRetry} />;
  }
  return (
    <section class="ots-card" aria-labelledby="otl-espn-title">
      <h2 id="otl-espn-title" data-page-heading>
        {props.heading ?? "No ESPN league yet"}
      </h2>
      <p>
        {has
          ? "It is here a few seconds after you do this."
          : "Open your league on ESPN in the browser that has the Handcuff extension. It is here a few seconds later."}
        <GetExtension /> Or <a href="/app/sample/">walk through a sample league</a>.
      </p>
      {token !== "" && (
        <p>
          Sign in with your own account on both the extension and this page: with a shared access
          key, a phone only sees leagues sent from the same network.
        </p>
      )}
      <button type="button" class="otl-refresh" onClick={onRetry}>
        Look again
      </button>
    </section>
  );
}
