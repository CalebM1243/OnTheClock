/** The Draft vs reality tab: the league's draft graded against its real season. */
import { DRAFT_CSS } from "./draft-styles";
import { MovesPanel } from "./Moves";
import type { LeagueTab } from "./types";

export const draftTab: LeagueTab = {
  id: "draft",
  label: "Draft vs reality",
  panel: (props) => <MovesPanel {...props} as="draft" />,
  css: DRAFT_CSS,
};
