/** The phone's two views: one club's weeks, and who is off each week. */
import type { JSX } from "preact";

import type { ClubSeasonOut } from "../core/api.gen";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { teamHref, type Club } from "../teams/clubs";
import type { Mine } from "./mine";
import { Names } from "./Names";
import { clubName, fullWords, PLAYOFF_HEADING, PLAYOFF_WEEKS, shortWords } from "./words";

export function ClubWeeks(props: {
  readonly club: Club;
  readonly season: ClubSeasonOut;
  readonly weeks: readonly number[];
  readonly now: number | null;
  readonly mine: Mine;
}): JSX.Element {
  const { club, weeks, now } = props;
  return (
    <section class="ots-card ons-card" aria-label={`${club.city} ${club.name}`}>
      <h2>
        <ClubLink code={club.code}>
          <ClubLogo code={club.code} /> {club.city} {club.name}
        </ClubLink>
      </h2>
      <Names players={props.mine.get(club.code)} />
      <ul class="ons-weeks">
        {weeks.map((week) => {
          const game = props.season.weeks[week - 1] ?? null;
          return (
            <li key={week} data-now={week === now} data-bye={game === null}>
              <span>
                Week {week}
                {week === now ? " (this week)" : ""}
              </span>
              <span aria-hidden="true">{shortWords(game)}</span>
              <span class="ot-sr">{fullWords(game)}</span>
              {week === PLAYOFF_WEEKS[0] && <small>{PLAYOFF_HEADING} start</small>}
            </li>
          );
        })}
      </ul>
      <a class="ons-more" href="#">
        All clubs
      </a>
    </section>
  );
}

export function ByWeek(props: {
  readonly clubs: readonly ClubSeasonOut[];
  readonly weeks: readonly number[];
  readonly now: number | null;
  readonly mine: Mine;
}): JSX.Element {
  return (
    <section class="ots-card ons-card" aria-label="Byes by week">
      <h2>Who is off each week</h2>
      <ul class="ons-weeks">
        {props.weeks.map((week) => {
          const off = props.clubs.filter((club) => (club.weeks[week - 1] ?? null) === null);
          return (
            <li key={week} data-now={week === props.now} class="ons-off">
              <strong>
                Week {week}
                {week === props.now ? " (this week)" : ""}
              </strong>
              {off.length === 0 ? (
                <span>No byes</span>
              ) : (
                <ul>
                  {off.map((club) => (
                    <li key={club.team}>
                      <a href={teamHref(club.team)}>{clubName(club.team)}</a>
                      <Names players={props.mine.get(club.team)} />
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
