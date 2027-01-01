/** "Dates this season", first on the League rules page (issue #2983). */
import type { JSX } from "preact";

import type { DateRow, LeagueRulesAnswer } from "../core/api.gen";
import { addAll, canAddAll } from "../site/calendar-add";
import { entries, farWords, whenWords } from "./season-dates";
import { isPast } from "./season-soon";
import type { Platform } from "./load";

function Line({ row, now }: { readonly row: DateRow; readonly now: number }): JSX.Element {
  const when = whenWords(row);
  const far = farWords(row, now);
  return (
    <li class={isPast(row, now) ? "otl-date-past" : undefined}>
      <b>{row.label}</b>
      {when !== "" && <span>{when}</span>}
      {far !== "" && <span class="otl-date-far">{far}</span>}
    </li>
  );
}

function AddDates(props: {
  readonly rules: LeagueRulesAnswer;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly now: number;
}): JSX.Element | null {
  const { rules, platform, leagueId, now } = props;
  if (rules.season === null) return null;
  const list = entries(
    rules.dates,
    {
      name: rules.leagueName ?? "Fantasy",
      league: `${platform}-${leagueId}`,
      season: rules.season,
      link: new URL("/app/league/#league-rules", location.href).href,
    },
    now,
  );
  if (list.length === 0 || !canAddAll(list)) return null;
  return (
    <p class="ot-calendar">
      <button type="button" class="ot-btn" onClick={() => addAll(list)}>
        Add to calendar
      </button>
      <span>If a date changes, add them again.</span>
    </p>
  );
}

export function SeasonDates(props: {
  readonly rules: LeagueRulesAnswer;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly now: number;
}): JSX.Element | null {
  const { rules, now } = props;
  if (rules.dates.length === 0) return null;
  return (
    <section class="ots-card otl-dates">
      <h2 data-page-heading>Dates this season</h2>
      <ul>
        {rules.dates.map((row) => (
          <Line key={row.key} row={row} now={now} />
        ))}
      </ul>
      <AddDates {...props} />
    </section>
  );
}
