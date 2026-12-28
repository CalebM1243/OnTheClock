/** The "Injury luck" tab: what players out hurt cost each team (docs/LUCK.md). */
import type { JSX } from "preact";

import { InjuryLuck } from "./InjuryLuck";
import { INJURY_CSS } from "./injury.styles";
import { NoLeague, useChosenLeague } from "./Moves";
import { PicturesFrom } from "./pics";
import { MORE } from "./more-meta";
import type { LeagueTab, TabProps } from "./types";

function InjuryPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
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
    <PicturesFrom platform={props.platform}>
      <InjuryLuck
        serverUrl={props.serverUrl}
        fetch={props.fetch}
        token={props.token}
        platform={props.platform}
        leagueId={leagueId}
        storage={props.storage}
      />
    </PicturesFrom>
  );
}

export const injuryTab: LeagueTab = {
  ...MORE.injuries,
  panel: (props) => <InjuryPanel {...props} />,
  css: INJURY_CSS,
};
