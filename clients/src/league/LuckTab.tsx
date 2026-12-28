/** The "Luck" tab: each team's record against what its scores earned (docs/LUCK.md). */
import { LUCK_CSS } from "./luck.styles";
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { MORE } from "./more-meta";

export const luckTab: LeagueTab = {
  ...MORE.luck,
  panel: (props) => <MovesPanel {...props} as="luck" />,
  css: LUCK_CSS,
};
