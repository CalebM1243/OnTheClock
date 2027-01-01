/** The practice draft's board: `ui/DraftBoard.tsx`, fed from the practice draft. */
import type { JSX } from "preact";

import type { DraftSnapshot } from "../core/api.gen";
import { LikelyPicks, type Guessing, type Guesses } from "../dashboard/LikelyPicks";
import { DraftGrid } from "../ui/DraftBoard";
import type { PracticeState } from "./load";

export { boardRows, shortName } from "../ui/DraftBoard";

export function DraftBoard(props: {
  readonly draft: PracticeState;
  readonly snapshot: DraftSnapshot | null;
  /** What the open squares can say; left out, they stay empty. */
  readonly guessing?: Guessing | undefined;
}): JSX.Element {
  const { draft, snapshot, guessing } = props;
  const auction = draft.auction !== null;
  const grid = (guesses: Guesses) => (
    <DraftGrid
      teams={draft.leaguemates}
      rounds={draft.rounds}
      slot={draft.slot}
      clock={draft.complete || auction ? null : draft.clock}
      auction={auction}
      picks={snapshot?.picks ?? []}
      {...guesses}
    />
  );
  if (snapshot === null || guessing === undefined) return grid({});
  return <LikelyPicks snapshot={snapshot} slot={draft.slot} {...guessing} draw={grid} />;
}
