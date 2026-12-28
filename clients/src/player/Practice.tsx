/** A player's practice this week, under his injury (issue #2576). A tap opens the practice
 * report at his club's game. */
import type { JSX } from "preact";

import type { PracticeLine } from "../core/api.gen";
import { CREDIT, shortDays } from "../core/practice-marks";

export function Practice(props: {
  readonly line: PracticeLine | undefined;
  readonly team: string | null;
}): JSX.Element | null {
  const days = shortDays(props.line);
  if (days === "") return null;
  const at = props.team !== null && /^[A-Z]{2,3}$/.test(props.team) ? `#club-${props.team}` : "";
  return (
    <p class="otv-practice">
      <a href={`/app/injuries/${at}`}>Practice: {days}</a>
      <small>{CREDIT}</small>
    </p>
  );
}
