/** On Waivers: the starting spots nobody on the bench fits, in the same row This week and
 * Lineup draw (issue #3074), so all three name the same move. The lineup is the one this
 * device kept; nothing is asked for while it has no such spot. */
import { createContext, type JSX } from "preact";
import { useContext } from "preact/hooks";

import type { LineupHoleOut, LineupOut, WaiverAdvice } from "../core/api.gen";
import { coverTexts, NO_ONE_THERE } from "./cover";
import { DropsLeague } from "./DropChoices";
import type { Asking } from "./find-player";
import { FixRow } from "./fix-row";
import { goalOf } from "./move-row";
import { hasStillFree, slotPosition } from "./still-free";
import { useFreeAt } from "./StillFree";

/** The lineup the Waivers tab reads its empty spots from, `null` without one. */
export const SpotLineup = createContext<LineupOut | null>(null);

/** The spots with no fix that no listed pickup covers: the rows the other pages draw. */
function bareSpots(lineup: LineupOut, advice: WaiverAdvice): readonly LineupHoleOut[] {
  if (lineup.week !== advice.week || lineup.best.length === 0) return [];
  const covers = coverTexts(lineup.holes, advice);
  return lineup.holes.filter(
    (hole, i) => hole.fix === null && covers[i] === "" && slotPosition(hole.slot) !== undefined,
  );
}

/** One spot's row, only while the week's games are on. */
function SpotRow(props: {
  readonly hole: LineupHoleOut;
  readonly lineup: LineupOut;
  readonly advice: WaiverAdvice;
  readonly asking: Asking;
}): JSX.Element | null {
  const { hole, asking } = props;
  const answer = useFreeAt(asking, hole.slot);
  if (answer?.inPlay !== true) return null;
  return (
    <div class="otl-bare-row">
      <FixRow
        hole={hole}
        goal={goalOf(props.lineup)}
        words={NO_ONE_THERE}
        asking={asking}
        advice={props.advice}
      />
    </div>
  );
}

export function SpotRows({ advice }: { readonly advice: WaiverAdvice }): JSX.Element | null {
  const lineup = useContext(SpotLineup);
  const asking = useContext(DropsLeague);
  if (lineup === null || asking === null || !hasStillFree(advice, asking.platform)) return null;
  return (
    <>
      {bareSpots(lineup, advice).map((hole, i) => (
        <SpotRow
          key={`${hole.slot}-${i}`}
          hole={hole}
          lineup={lineup}
          advice={advice}
          asking={asking}
        />
      ))}
    </>
  );
}
