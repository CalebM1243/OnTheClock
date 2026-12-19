/** The "Lineup regret" tab: the points each team left on its bench, week by week. */
import { MovesPanel } from "./Moves";
import { REGRET_CSS } from "./regret.styles";
import type { LeagueTab } from "./types";

export const regretTab: LeagueTab = {
  id: "regret",
  label: "Lineup regret",
  panel: (props) => <MovesPanel {...props} as="regret" />,
  css: REGRET_CSS,
};
