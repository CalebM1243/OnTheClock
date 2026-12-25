/** The Draft vs reality tab: the league's draft graded against its real season. */
import { DRAFT_CSS } from "./draft-styles";
import { MovesPanel } from "./MovesPanel";
import type { LeagueTab } from "./types";
import { MORE } from "./more-meta";

export const draftTab: LeagueTab = {
  ...MORE.draft,
  panel: (props) => <MovesPanel {...props} as="draft" />,
  css: DRAFT_CSS,
};
