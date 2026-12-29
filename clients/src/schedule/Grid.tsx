/** The laptop's grid: clubs down the side, weeks across. The club column and the week row
 * stay in view; only the grid scrolls. */
import type { JSX } from "preact";

import type { ClubSeasonOut } from "../core/api.gen";
import { ClubLogo } from "../teams/ClubLogo";
import { teamHref } from "../teams/clubs";
import type { Mine } from "./mine";
import { Names } from "./Names";
import { clubName, fullWords, PLAYOFF_HEADING, PLAYOFF_WEEKS, shortWords } from "./words";
import { MoreRight } from "../site/MoreRight";

interface GridProps {
  readonly clubs: readonly ClubSeasonOut[];
  readonly weeks: readonly number[];
  /** The week being played, or `null` out of season. */
  readonly now: number | null;
  readonly mine: Mine;
  readonly season: number;
}

function Head(props: {
  readonly weeks: readonly number[];
  readonly now: number | null;
}): JSX.Element {
  const playoffs = props.weeks.filter((w) => PLAYOFF_WEEKS.includes(w));
  const before = props.weeks.filter((w) => w < (PLAYOFF_WEEKS[0] ?? 0));
  const after = props.weeks.length - before.length - playoffs.length;
  return (
    <thead>
      {playoffs.length > 0 && (
        <tr class="ons-groups">
          <td colSpan={before.length + 1} />
          <th scope="colgroup" colSpan={playoffs.length}>
            {PLAYOFF_HEADING}
          </th>
          {after > 0 && <td colSpan={after} />}
        </tr>
      )}
      <tr>
        <th scope="col">Club</th>
        {props.weeks.map((week) => (
          <th key={week} scope="col" data-now={week === props.now}>
            <span aria-hidden="true">{week}</span>
            <span class="ot-sr">
              Week {week}
              {week === props.now ? ", this week" : ""}
            </span>
          </th>
        ))}
      </tr>
    </thead>
  );
}

export function Grid(props: GridProps): JSX.Element {
  return (
    <MoreRight scroll="ons-scroll" label={`The ${props.season} grid`}>
      <table class="ons-grid">
        <Head weeks={props.weeks} now={props.now} />
        <tbody>
          {props.clubs.map((club) => (
            <tr key={club.team}>
              <th scope="row">
                <a href={teamHref(club.team)}>
                  <ClubLogo code={club.team} />
                  <span aria-hidden="true">{club.team}</span>
                  <span class="ot-sr">{clubName(club.team)}</span>
                </a>
                <Names players={props.mine.get(club.team)} />
              </th>
              {props.weeks.map((week) => {
                const game = club.weeks[week - 1] ?? null;
                return (
                  <td key={week} data-now={week === props.now} data-bye={game === null}>
                    <span aria-hidden="true">{shortWords(game)}</span>
                    <span class="ot-sr">{fullWords(game)}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </MoreRight>
  );
}
