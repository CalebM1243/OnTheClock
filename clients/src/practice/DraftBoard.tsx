/** The practice draft's board: `ui/DraftBoard.tsx`, fed from the practice draft. */
import type { JSX } from "preact";

import type { DraftSnapshot } from "../core/api.gen";
import { DraftGrid } from "../ui/DraftBoard";
import type { PracticeState } from "./load";

export { boardRows, shortName } from "../ui/DraftBoard";

export function DraftBoard(props: {
  readonly draft: PracticeState;
  readonly snapshot: DraftSnapshot | null;
}): JSX.Element {
  const { draft, snapshot } = props;
  const auction = draft.auction !== null;
  return (
    <DraftGrid
      teams={draft.leaguemates}
      rounds={draft.rounds}
      slot={draft.slot}
      clock={draft.complete || auction ? null : draft.clock}
      auction={auction}
      picks={snapshot?.picks ?? []}
    />
  );
}
