/**
 * His game log: every week behind us, newest first, with his points, who his team played
 * and what he did, as the server words it. Closed until it is asked for, so the view stays
 * as short as it was.
 */
import type { JSX } from "preact";

import type { Week } from "./WeekBars";

/** The weeks behind us, newest first; a game still on is not in the log yet. */
export function loggedWeeks(weeks: readonly Week[]): Week[] {
  return weeks.filter((week) => !week.ahead && week.live !== true).reverse();
}

function score(week: Week): string {
  if (week.bye) return "Bye";
  return week.points === null ? "Didn't play" : week.points.toFixed(1);
}

export function GameLog(props: { readonly weeks: readonly Week[] }): JSX.Element | null {
  const logged = loggedWeeks(props.weeks);
  if (!logged.some((week) => week.points !== null)) return null;
  return (
    <details class="otv-log">
      <summary>
        Game log <small>{logged.length === 1 ? "1 week" : `${logged.length} weeks`}</small>
      </summary>
      <ol reversed>
        {logged.map((week) => (
          <li key={week.week} data-none={week.points === null}>
            <span class="otv-log-wk">Week {week.week}</span>
            <span class="otv-log-vs">{week.bye ? "" : week.against?.replace("@ ", "at ")}</span>
            <strong>{score(week)}</strong>
            {week.line !== undefined && <span class="otv-log-did">{week.line}</span>}
          </li>
        ))}
      </ol>
    </details>
  );
}
