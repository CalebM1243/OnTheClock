/**
 * The games the picked team still has to play, with its chance in each (issue #1928): the
 * road behind the playoff chance above. This week's game has no figure here: This week's
 * chance uses the real lineups, and two numbers for one game would look like a mistake.
 */
import type { JSX } from "preact";

import type { OddsGameOut, PlayoffOdds } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { teamLabel, teamLabelFor } from "./names";
import { percent } from "./oddsChart";
import { Figure, TeamRow } from "./TeamRow";

interface Left {
  /** The team's games by week; null is a week it sits out. */
  readonly rows: readonly { readonly week: number; readonly game: OddsGameOut | null }[];
  /** Weeks still to play whose schedule isn't known. */
  readonly unknown: readonly number[];
}

/** What is left of `team`'s regular season, or null when the answer lists no games. */
export function gamesLeft(odds: PlayoffOdds, team: number): Left | null {
  const ahead = odds.ahead ?? [];
  const first = odds.weeks[0];
  const played = odds.weeks.at(-1);
  if (ahead.length === 0 || first === undefined || played === undefined) return null;
  const rows: Left["rows"][number][] = [];
  const unknown: number[] = [];
  for (let week = played + 1; week < first + odds.regularWeeks; week++) {
    const listed = ahead.filter((g) => g.week === week);
    if (listed.length === 0) unknown.push(week);
    else rows.push({ week, game: listed.find((g) => g.team === team) ?? null });
  }
  return { rows, unknown };
}

/** "4 games left, about 2.3 wins expected." */
export function leftLine(odds: PlayoffOdds, left: Left): string {
  const games = left.rows.flatMap((row) => (row.game === null ? [] : [row.game]));
  const wins = games.reduce((sum, g) => sum + g.chance, 0);
  const noun = games.length === 1 ? "game" : "games";
  const against = odds.medianGame ? " against teams" : "";
  return `${games.length} ${noun}${against} left, about ${wins.toFixed(1)} wins expected.`;
}

function unknownLine(weeks: readonly number[]): string {
  const which = weeks.length === 1 ? `week ${weeks[0]}` : `weeks ${weeks.join(", ")}`;
  return `Not counted: ${which}, because the schedule isn't known yet.`;
}

export function GamesLeft(props: {
  readonly odds: PlayoffOdds;
  readonly team: number | null;
}): JSX.Element | null {
  const { odds, team } = props;
  if (team === null) return null;
  const left = gamesLeft(odds, team);
  if (left === null) return null;
  const mine = team === odds.mine;
  const thisWeek = (odds.weeks.at(-1) ?? 0) + 1;
  return (
    <section class="ots-card" aria-labelledby="otl-left-title">
      <h2 id="otl-left-title">
        {mine ? "Games left" : `Games left for ${teamLabel(odds.teamNames, team)}`}
      </h2>
      <p class="otl-team-sub">{leftLine(odds, left)}</p>
      <ul class="otl-teams otl-left">
        {left.rows.map(({ week, game }) => (
          <li key={week}>
            {game === null ? (
              <>
                <WeekMark week={week} />
                <span class="otl-team-words">No game this week</span>
              </>
            ) : (
              <Game odds={odds} game={game} live={week === thisWeek} mine={mine} />
            )}
          </li>
        ))}
      </ul>
      {left.unknown.length > 0 && <p class="otl-note">{unknownLine(left.unknown)}</p>}
    </section>
  );
}

function WeekMark(props: { readonly week: number }): JSX.Element {
  return (
    <span class="otl-place">
      <span class="otl-fig-under">Wk</span> {props.week}
    </span>
  );
}

function Game(props: {
  readonly odds: PlayoffOdds;
  readonly game: OddsGameOut;
  /** This week's game: a link to This week in place of a figure. */
  readonly live: boolean;
  /** The row's chance is your own team's. */
  readonly mine: boolean;
}): JSX.Element {
  const { odds, game, live, mine } = props;
  return (
    <>
      <WeekMark week={game.week} />
      <TeamRow
        team={game.opponent}
        name={teamLabelFor(odds.teamNames, game.opponent, odds.mine)}
        mine={game.opponent === odds.mine}
        size="s"
        right={
          live ? (
            <a class="otl-left-now" href="#week">
              This week
              <Icon name="chevron-right" />
            </a>
          ) : (
            <Figure under="to win">{percent(game.chance)}</Figure>
          )
        }
      >
        {!live && (
          <span class="otl-meter" data-mine={mine ? "" : undefined} aria-hidden="true">
            <span style={{ width: `${(game.chance * 100).toFixed(1)}%` }} />
          </span>
        )}
      </TeamRow>
    </>
  );
}
