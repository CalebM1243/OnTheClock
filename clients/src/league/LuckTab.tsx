/** The "Luck" tab: each team's record against what its scores earned (docs/LUCK.md). */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { meta } from "./more-meta";

export const luckTab: LeagueTab = {
  ...meta("luck"),
  panel: (props) => <MovesPanel {...props} as="luck" />,
};
