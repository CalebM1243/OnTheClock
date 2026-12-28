/** The "All-league team" tab: named from the same graded season as Season recap. */
import { ALL_LEAGUE_CSS } from "./all-league.styles";
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { MORE } from "./more-meta";

export const allLeagueTab: LeagueTab = {
  ...MORE.stars,
  panel: (props) => <MovesPanel {...props} as="stars" />,
  css: ALL_LEAGUE_CSS,
};
