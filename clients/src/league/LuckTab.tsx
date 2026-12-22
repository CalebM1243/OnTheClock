/** The "Luck" tab: each team's record against what its scores earned (docs/LUCK.md). */
import { LUCK_CSS } from "./luck.styles";
import { MovesPanel } from "./Moves";
import type { LeagueTab } from "./types";

export const luckTab: LeagueTab = {
  needsOpponents: true,
  id: "luck",
  label: "Luck",
  panel: (props) => <MovesPanel {...props} as="luck" />,
  css: LUCK_CSS,
};
