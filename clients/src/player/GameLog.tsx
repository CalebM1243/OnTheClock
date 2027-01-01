/**
 * His game log: every week behind us, newest first, with his points, who his team played
 * and what he did, as the server words it. Closed until it is asked for, so the view stays
 * as short as it was.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { Week } from "./WeekBars";

/** The weeks behind us, newest first; a game still on is not in the log yet. */
export function loggedWeeks(weeks: readonly Week[]): Week[] {
  return weeks.filter((week) => !week.ahead && week.live !== true).reverse();
}

function score(week: Week): string {
  if (week.bye) return "Bye";
  return week.points === null ? "Didn't play" : week.points.toFixed(1);
}

export function GameLog(props: {
  readonly weeks: readonly Week[];
  /** What a week's points are made of, shown under its row when they are tapped; not there
   * where nobody can be asked. */
  readonly parts?: ((week: number) => JSX.Element) | undefined;
}): JSX.Element | null {
  const [open, setOpen] = useState<number | null>(null);
  const { parts } = props;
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
            {parts === undefined || week.points === null ? (
              <strong>{score(week)}</strong>
            ) : (
              <button
                type="button"
                class="otv-tap-points"
                aria-label={`${score(week)} points in week ${week.week}: what they are made of`}
                aria-expanded={open === week.week}
                onClick={() => setOpen(open === week.week ? null : week.week)}
              >
                <strong>{score(week)}</strong>
              </button>
            )}
            {week.line !== undefined && <span class="otv-log-did">{week.line}</span>}
            {parts !== undefined && open === week.week && parts(week.week)}
          </li>
        ))}
      </ol>
    </details>
  );
}
