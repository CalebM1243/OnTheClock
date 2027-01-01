/** The Season recap's button to the cards, shown once the season is over and there are
 * enough facts to make five cards of (issue #2200). */
import type { JSX } from "preact";

import type { RecapInput } from "../league/recap-text";
import { isOver, storyCards } from "./cards";

export function SeasonCardsLink(props: {
  readonly input: RecapInput;
  readonly you: number | null | undefined;
}): JSX.Element | null {
  const { input, you } = props;
  if (you === null || you === undefined || !isOver(input)) return null;
  if (storyCards(input, you).length === 0) return null;
  return (
    <a class="ot-btn" data-kind="primary" href="../season/">
      See your season in cards
    </a>
  );
}
