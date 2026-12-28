/** The Trades and pickups, Season recap and Managers pages: all read the graded moves of
 * the league chosen on the Waivers tab (Sleeper) or the ESPN league the extension sent. */
import type { JSX } from "preact";

import { DraftVsReality } from "./DraftVsReality";
import { usernameFor, type Platform } from "./load";
import { MORE } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { PicturesFrom } from "./pics";
import { PROFILES_CSS } from "./profiles.styles";
import { RECAP_CSS } from "./recap.styles";
import { Transactions } from "./Transactions";
import { TRADES_CSS } from "./trades.styles";
import { WEEK_BY_WEEK_CSS } from "./week-by-week.styles";
import type { LeagueTab } from "./types";
import type { PanelProps } from "./Waivers";

/** The graded trades and pickups of the league chosen on the Waivers tab (Sleeper) or
 * the ESPN league the extension last sent. */
export function MovesPanel(
  props: PanelProps & {
    readonly platform: Platform;
    readonly as:
      | "moves"
      | "managers"
      | "recap"
      | "whatif"
      | "draft"
      | "regret"
      | "luck"
      | "standings"
      | "weekly";
  },
): JSX.Element {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  const username = platform === "sleeper" ? usernameFor(props.storage, leagueId) : undefined;
  const shared = { serverUrl, fetch, token, platform, leagueId, onKey: props.onKey, username };
  return (
    <PicturesFrom platform={platform}>
      {props.as === "draft" ? (
        <DraftVsReality {...shared} />
      ) : (
        <Transactions {...shared} page={props} as={props.as} />
      )}
    </PicturesFrom>
  );
}

export const movesTab: LeagueTab = {
  ...MORE.moves,
  panel: (props) => <MovesPanel {...props} as="moves" />,
  css: TRADES_CSS,
};

export const recapTab: LeagueTab = {
  ...MORE.recap,
  panel: (props) => <MovesPanel {...props} as="recap" />,
  css: RECAP_CSS,
};

export const managersTab: LeagueTab = {
  ...MORE.managers,
  panel: (props) => <MovesPanel {...props} as="managers" />,
  css: PROFILES_CSS,
};

export const weeklyTab: LeagueTab = {
  ...MORE.weekly,
  panel: (props) => <MovesPanel {...props} as="weekly" />,
  css: WEEK_BY_WEEK_CSS,
};
