/** The Draft vs reality tab: the league's draft graded against its real season. */
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { meta } from "./more-meta";

export const draftTab: LeagueTab = {
  ...meta("draft"),
  panel: (props) => <MovesPanel {...props} as="draft" />,
};
