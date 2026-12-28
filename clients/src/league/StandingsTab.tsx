/** The "Standings" page: every team's record and points, in the order of the race. */
import { MORE } from "./more-meta";
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";

export const standingsTab: LeagueTab = {
  ...MORE.standings,
  panel: (props) => <MovesPanel {...props} as="standings" />,
};
