/** The credit Fantasy Football Calculator asks for, on every page that shows its average
 * picks (#2918): anyone but the owner is shown theirs. */
import type { JSX } from "preact";

export const PICKS_URL = "https://fantasyfootballcalculator.com";

/** Nothing for Sleeper's list, which the page names itself. */
export function PicksCredit(props: {
  readonly from: "sleeper" | "ffc" | undefined;
  readonly class?: string;
}): JSX.Element | null {
  if (props.from !== "ffc") return null;
  return (
    <p class={props.class}>
      Average picks from{" "}
      <a href={PICKS_URL} rel="noopener noreferrer" target="_blank">
        Fantasy Football Calculator
      </a>
      .
    </p>
  );
}
