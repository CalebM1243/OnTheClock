/** The "Rivalries" tab: your record against each leaguemate over the seasons read. */
import type { JSX } from "preact";

import { NoLeague, useChosenLeague } from "./Moves";
import { Rivalries } from "./Rivalries";
import { RIVALRIES_CSS } from "./rivalries.styles";
import type { LeagueTab, TabProps } from "./types";

function RivalriesPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (leagueId === undefined || leagueId === null) {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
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
  needsOpponents: true,
  id: "rivalries",
  label: "Rivalries",
  panel: (props) => <RivalriesPanel {...props} />,
  css: RIVALRIES_CSS,
};
