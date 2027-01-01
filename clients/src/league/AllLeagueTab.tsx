/** The "All-league team" tab: named from the same graded season as Season recap. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { meta } from "./more-meta";

export const allLeagueTab: LeagueTab = {
  ...meta("stars"),
  panel: (props) => <MovesPanel {...props} as="stars" />,
};
