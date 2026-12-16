/** The "What if" tab: each team's record with and without the league's trades. */
import { MovesPanel } from "./Moves";
import type { LeagueTab } from "./types";

export const whatifTab: LeagueTab = {
  id: "whatif",
  label: "What if",
  panel: (props) => <MovesPanel {...props} as="whatif" />,
};
