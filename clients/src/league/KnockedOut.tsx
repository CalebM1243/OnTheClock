/**
 * This week for someone knocked out of a guillotine league (issue #1463): how it ended, who
 * is still in, and the recap of that week. One card in place of the whole tab.
 */
import type { JSX } from "preact";

import type { Guillotine } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";
import { askForWeek } from "./asked-week";
import { placeText } from "./guillotine-week";

export function outTitle(week: number | null): string {
  return week === null ? "Your team is out" : `Knocked out in week ${week}`;
}

export function KnockedOut(props: {
  readonly week: number | null;
  /** `null` while the waiver answer that lists the teams is on its way or failed. */
  readonly league: Guillotine | null;
  readonly onOpen: (id: string) => void;
  /** What stands where the list will be. */
  readonly missing?: JSX.Element | null;
}): JSX.Element {
  const { week, league } = props;
  const place = league === null ? null : placeText(league);
  return (
    <section class="ots-card otl-gone" aria-labelledby="otl-week-title">
      <h2 id="otl-week-title" data-page-heading>
        {outTitle(week)}
      </h2>
      {place !== null && <p class="otl-gone-place">{place}</p>}
      {league === null ? (
        props.missing
      ) : (
        <>
          <h3 class="otl-group">
            Still in: {league.teams.length === 1 ? "1 team" : `${league.teams.length} teams`}
          </h3>
          <ul class="otl-gone-teams">
            {league.teams.map((team) => (
              <li key={team.teamId ?? team.name} class="ot-taps">
                {team.teamId === null || team.teamId === undefined ? (
                  <TeamDisc team={1} name={team.name} />
                ) : (
                  <TeamTap team={team.teamId} name={team.name} />
                )}
                {team.name}
              </li>
            ))}
          </ul>
          {week !== null && (
            <button
              type="button"
              class="ot-btn"
              onClick={() => {
                askForWeek(week);
                props.onOpen("week-recap");
              }}
            >
              See the week {week} recap
            </button>
          )}
        </>
      )}
    </section>
  );
}
