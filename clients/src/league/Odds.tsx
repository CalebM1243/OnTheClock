/** The Playoff odds tab: weekly playoff and title chances of the Sleeper league chosen
 * on the Waivers tab, or of the ESPN league the extension last sent. */
import type { JSX } from "preact";

import { loadChoice } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { ODDS_CSS } from "./odds.styles";
import { PlayoffOdds } from "./PlayoffOdds";
import type { LeagueTab, TabProps } from "./types";

function OddsPanel(props: TabProps): JSX.Element {
  const { serverUrl, storage, fetch, token, platform } = props;
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague leagueId={leagueId} platform={platform} storage={storage} token={token} />;
  }
  return (
    <PlayoffOdds
      serverUrl={serverUrl}
      fetch={fetch}
      token={token}
      platform={platform}
      leagueId={leagueId}
      username={platform === "sleeper" ? (loadChoice(storage)?.username ?? "") : ""}
      storage={storage}
    />
  );
}

export const oddsTab: LeagueTab = {
  needsOpponents: true,
  id: "odds",
  label: "Playoff odds",
  panel: (props) => <OddsPanel {...props} />,
  css: ODDS_CSS,
};
