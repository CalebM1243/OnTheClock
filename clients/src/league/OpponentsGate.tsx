/** The chosen tab's panel, or, for a tab that assumes head-to-head games while the
 * ESPN league shown is a guillotine one, a note saying why it has nothing. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadEspnLeagues } from "./load";
import type { LeagueTab, TabProps } from "./types";
import { ESPN_CHOICE_KEY } from "./Waivers";

export function OpponentsGate(
  props: TabProps & { readonly tab?: LeagueTab | undefined },
): JSX.Element {
  const { tab, ...shared } = props;
  const { serverUrl, storage, fetch, token, platform } = shared;
  const check = platform === "espn" && tab?.needsOpponents === true;
  const [guillotine, setGuillotine] = useState(false);
  useEffect(() => {
    if (!check) return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (!live || result.kind !== "ok") return;
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      const league = result.leagues.find((k) => k.leagueId === kept) ?? result.leagues[0];
      setGuillotine(league?.guillotine === true);
    });
    return () => {
      live = false;
    };
  }, [check, tab?.id, fetch, serverUrl, token, storage]);
  if (check && guillotine) {
    return (
      <p class="ots-status">
        This is a guillotine league: there are no head-to-head games, so {tab.label.toLowerCase()}{" "}
        doesn't apply.
      </p>
    );
  }
  return <>{tab?.panel(shared)}</>;
}
