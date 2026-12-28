/** "Your dynasty roster" under More (issue #1567): what the team is worth
 * by the Dynasty page's values, since the four tabs count this season only. Shown for a dynasty league (tabs.ts). */
import type { JSX } from "preact";

import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { DynastyRoster, useDynastyRoster } from "./DynastyRoster";
import { Loading } from "./Loading";
import { NoLeague, useChosenLeague } from "./Moves";
import { MORE } from "./more-meta";
import { NeedsKey } from "./NeedsKey";
import { WORTH_CSS } from "./roster.styles";
import type { LeagueTab, TabProps } from "./types";

function RosterPage(props: TabProps): JSX.Element {
  const chosen = useChosenLeague(props);
  const leagueId = typeof chosen === "string" ? chosen : null;
  const { read, again } = useDynastyRoster({ ...props, leagueId });
  if (typeof chosen !== "string") return <NoLeague {...props} leagueId={chosen} />;
  if (read === undefined) return <Loading shape="rows">Adding up your roster…</Loading>;
  if (read.kind === "ok") return <DynastyRoster roster={read.roster} />;
  if (read.kind === "needs-key") return <NeedsKey wrongKey={read.wrongKey} />;
  if (read.kind === "none" || read.kind === "stale") {
    return (
      <Empty
        heading="No roster values for this league"
        headingId="otl-worth-none"
        action={{ label: "Open Dynasty values", href: "/app/dynasty/" }}
      >
        They are for Sleeper dynasty leagues where your team has players.
      </Empty>
    );
  }
  return <Problem page what="your roster's values" message={read.message} onRetry={again} />;
}

export const rosterTab: LeagueTab = {
  ...MORE.roster,
  panel: (props) => <RosterPage {...props} />,
  css: WORTH_CSS,
};
