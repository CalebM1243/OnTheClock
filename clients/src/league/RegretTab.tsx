/** The "Lineup regret" tab: the points each team left on its bench, week by week. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { MORE } from "./more-meta";

export const regretTab: LeagueTab = {
  ...MORE.regret,
  panel: (props) => <MovesPanel {...props} as="regret" />,
};
