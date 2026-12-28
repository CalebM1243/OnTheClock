/** The "What if" tab: each team's record with and without the league's trades. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { WHATIF_CSS } from "./whatif.styles";
import { MORE } from "./more-meta";

export const whatifTab: LeagueTab = {
  ...MORE.whatif,
  panel: (props) => <MovesPanel {...props} as="whatif" />,
  css: WHATIF_CSS,
};
