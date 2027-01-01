/** The "What if" tab: each team's record with and without the league's trades. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { meta } from "./more-meta";

export const whatifTab: LeagueTab = {
  ...meta("whatif"),
  panel: (props) => <MovesPanel {...props} as="whatif" />,
};
