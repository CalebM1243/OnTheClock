/** "Your dynasty roster" under More (issue #1567): what the team is worth
 * by the Dynasty page's values, since the four tabs count this season only. Shown for a dynasty league (tabs.ts). */
import type { JSX } from "preact";

import { Empty } from "../site/Empty";
import { DynastyRoster, useDynastyRoster } from "./DynastyRoster";
import { Loading } from "./Loading";
import { NoLeague, useChosenLeague } from "./Moves";
import { MORE } from "./more-meta";
import { WORTH_CSS } from "./roster.styles";
import type { LeagueTab, TabProps } from "./types";

function RosterPage(props: TabProps): JSX.Element {
  const chosen = useChosenLeague(props);
  const leagueId = typeof chosen === "string" ? chosen : null;
  const roster = useDynastyRoster({ ...props, leagueId });
  if (typeof chosen !== "string") return <NoLeague {...props} leagueId={chosen} />;
  if (roster === undefined) return <Loading shape="rows">Adding up your roster…</Loading>;
  if (roster === null) {
    return (
      <Empty
        heading="We can't show your roster's values right now"
        headingId="otl-worth-none"
        action={{ label: "Open Dynasty values", href: "/app/dynasty/" }}
      >
        Every player's value is on the Dynasty page.
      </Empty>
    );
  }
  return <DynastyRoster roster={roster} />;
}

export const rosterTab: LeagueTab = {
  ...MORE.roster,
  panel: (props) => <RosterPage {...props} />,
  css: WORTH_CSS,
};
