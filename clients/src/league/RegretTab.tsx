/** The "Lineup regret" tab: the points each team left on its bench, week by week. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { meta } from "./more-meta";

export const regretTab: LeagueTab = {
  ...meta("regret"),
  panel: (props) => <MovesPanel {...props} as="regret" />,
};
