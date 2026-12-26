/** This week's other scores, in a closed card under the jobs (issue #1428). They came with
 * the lineup, so opening it asks for nothing. */
import type { JSX } from "preact";

import type { AroundOut, LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { ageText } from "./load";
import { GameRows } from "./GameRows";
import { Figure, TeamRow } from "./TeamRow";

export const AROUND_CSS = `
.ots-frame .otl-otherscores > summary { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-otherscores > .otl-note { margin: 0 0 var(--ot-space-3); }
.otl-otherscores > :is(h3, .otl-idle) { margin: var(--ot-space-4) 0 0; }
@media (min-width: 700px) { .otl-otherscores > .otl-games { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--ot-space-6); } .otl-games > li:nth-child(2) { border-top: 0; padding-top: 0; } }
`;

const score = (points: number | null): string => (points === null ? "–" : points.toFixed(1));

/** "3 left", "Done", or nothing where a starter's game isn't known. */
function leftText(side: TeamScoreOut): string | null {
  if (side.left === null) return null;
  return side.left === 0 ? "Done" : `${side.left} left`;
}

/** The winner's number once nobody on either side is left to play, else null. */
export function winnerOf(game: LeagueGameOut): number | null {
  const { first: a, second: b } = game;
  if (a.left !== 0 || b.left !== 0 || a.points === null || b.points === null) return null;
  if (Math.abs(a.points - b.points) < 0.005) return null;
  return Number((a.points > b.points ? a : b).teamId);
}

function Game(props: { readonly game: LeagueGameOut; readonly mine: number | null }): JSX.Element {
  const { game } = props;
  return (
    <li>
      <div class="otl-game">
        <GameRows
          sides={[game.first, game.second].map((side) => ({
            team: Number(side.teamId),
            name: side.name,
            points: score(side.points),
            left: leftText(side),
          }))}
          winner={winnerOf(game)}
          mine={props.mine}
        />
      </div>
    </li>
  );
}

function Ranked(props: {
  readonly teams: readonly TeamScoreOut[];
  readonly mine: number | null;
}): JSX.Element {
  return (
    <ol class="otl-teams">
      {props.teams.map((team, i) => (
        <li key={team.teamId}>
          <TeamRow
            team={Number(team.teamId)}
            name={team.name}
            mine={Number(team.teamId) === props.mine}
            place={i + 1}
            right={<Figure under={leftText(team) ?? undefined}>{score(team.points)}</Figure>}
            size="s"
          />
        </li>
      ))}
    </ol>
  );
}

export function AroundLeague(props: {
  readonly around: AroundOut;
  /** My team's number on the platform. */
  readonly mine: string | undefined;
  readonly now: number;
}): JSX.Element {
  const { games, ranked, idle } = props.around;
  const asOf = props.around.asOf ?? null;
  const mine = props.mine ? Number(props.mine) : null;
  return (
    <details class="ots-card otl-otherscores">
      <summary>Around the league</summary>
      {asOf !== null && (
        <p class="otl-note">
          As of {ageText(asOf, props.now).replace(" old", " ago")}, when your league was last read
          on ESPN.
        </p>
      )}
      {games.length > 0 && (
        <ul class="otl-teams otl-games">
          {games.map((game) => (
            <Game key={game.first.teamId} game={game} mine={mine} />
          ))}
        </ul>
      )}
      {ranked.length > 0 && (
        <>
          {games.length > 0 && <h3 class="otl-group">Other scores</h3>}
          <Ranked teams={ranked} mine={mine} />
        </>
      )}
      {idle.length > 0 && <p class="otl-note otl-idle">No game this week: {idle.join(", ")}.</p>}
    </details>
  );
}
