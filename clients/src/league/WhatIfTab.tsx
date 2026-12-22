/** The "What if" tab: each team's record with and without the league's trades. */
import { MovesPanel } from "./Moves";
import type { LeagueTab } from "./types";
import { WHATIF_CSS } from "./whatif.styles";

export const whatifTab: LeagueTab = {
  needsOpponents: true,
  id: "whatif",
  label: "What if",
  panel: (props) => <MovesPanel {...props} as="whatif" />,
  css: WHATIF_CSS,
};
