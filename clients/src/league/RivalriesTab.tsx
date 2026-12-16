/** The "Rivalries" tab: your record against each leaguemate over the seasons read. */
import type { JSX } from "preact";

import { noLeague, useLeagueId } from "./Moves";
import { Rivalries } from "./Rivalries";
import { RIVALRIES_CSS } from "./rivalries.styles";
import type { LeagueTab, TabProps } from "./types";

function RivalriesPanel(props: TabProps): JSX.Element {
  const leagueId = useLeagueId(props);
  if (leagueId === undefined || leagueId === null) {
    return noLeague(leagueId, props.platform) as JSX.Element;
  }
  return (
    <Rivalries
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={leagueId}
      storage={props.storage}
    />
  );
}

export const rivalriesTab: LeagueTab = {
  id: "rivalries",
  label: "Rivalries",
  panel: (props) => <RivalriesPanel {...props} />,
  css: RIVALRIES_CSS,
};
