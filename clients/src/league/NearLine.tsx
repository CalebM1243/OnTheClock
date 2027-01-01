/** The one line under the score while somebody is near the goal line. Its place is kept while
 * games are on, so nothing moves as it comes and goes. */
import type { JSX } from "preact";

import type { LineupOut } from "../core/api.gen";
import { nearLine, useCalmly } from "./goal-line";

export function NearLine({ lineup }: { readonly lineup: LineupOut }): JSX.Element {
  const words = nearLine(lineup);
  const said = useCalmly(words);
  return (
    <>
      <p class="otl-near" aria-hidden="true">
        {words}
      </p>
      <span class="ot-sr" role="status">
        {said}
      </span>
    </>
  );
}
