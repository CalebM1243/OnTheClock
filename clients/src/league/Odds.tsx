/** The Playoff odds tab: weekly playoff and title chances of the Sleeper league chosen
 * on the Waivers tab, or of the ESPN league the extension last sent. */
import { BRACKET_CSS } from "./bracket.styles";
import { SCRUB_CSS } from "./chart-scrub";
import type { JSX } from "preact";

import { chosenLeague } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { ODDS_CSS } from "./odds.styles";
import { PLACES_CSS } from "./places.styles";
import { PlayoffOdds } from "./PlayoffOdds";
import type { LeagueTab, TabProps } from "./types";
import { MORE } from "./more-meta";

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
      username={chosenLeague(storage, platform)?.username ?? ""}
      storage={storage}
    />
  );
}

export const oddsTab: LeagueTab = {
  ...MORE.odds,
  panel: (props) => <OddsPanel {...props} />,
  css: `${ODDS_CSS}${SCRUB_CSS}${BRACKET_CSS}${PLACES_CSS}`,
};
