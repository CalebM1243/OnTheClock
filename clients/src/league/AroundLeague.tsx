/** This week's other scores, in a closed card under the jobs (issue #1428), with who is
 * likelier to win each game still open; before the first kickoff, the forecasts alone. They came with the lineup, so opening it asks for
 * nothing. */
import type { JSX } from "preact";

import type { AroundOut, LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { percent } from "../core/format";
import { ageText } from "./load";
import { GameRows } from "./GameRows";
import { Figure, TeamRow } from "./TeamRow";

export const AROUND_CSS = `
.ots-frame .otl-otherscores > summary { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-otherscores > .otl-note { margin: 0 0 var(--ot-space-3); }
.otl-otherscores > :is(h3, .otl-idle) { margin: var(--ot-space-4) 0 0; }
.otl-gamecall { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-gamecall > b { color: var(--ot-text); font-weight: 600; }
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

/** Who is likelier to win a game still open and where the scores are headed, the likelier
 * side first; null once it is decided, and where the server gave no forecast. */
export function callOf(game: LeagueGameOut): { lead: string | null; rest: string } | null {
  const { first: a, second: b } = game;
  const [chance, mine, theirs] = [a.chance ?? null, a.projected ?? null, b.projected ?? null];
  if (chance === null || mine === null || theirs === null) return null;
  if ((a.left === 0 && b.left === 0) || chance <= 0 || chance >= 1) return null;
  const ahead = chance >= 0.5;
  const ends = ahead ? [mine, theirs] : [theirs, mine];
  const rest = `projected ${ends.map((points) => points.toFixed(1)).join(" to ")}`;
  if (Math.abs(chance - 0.5) < 0.005) return { lead: null, rest: `Even, ${rest}` };
  return {
    lead: (ahead ? a : b).name,
    rest: `${percent(ahead ? chance : 1 - chance)} to win, ${rest}`,
  };
}

function Game(props: {
  readonly game: LeagueGameOut;
  readonly mine: number | null;
  /** Before the week's first kickoff: no scores yet, only the forecast. */
  readonly before: boolean;
}): JSX.Element {
  const { game } = props;
  const call = callOf(game);
  return (
    <li>
      <div class="otl-game">
        <GameRows
          sides={[game.first, game.second].map((side) => ({
            team: Number(side.teamId),
            name: side.name,
            points: props.before ? null : score(side.points),
            left: props.before ? null : leftText(side),
          }))}
          winner={winnerOf(game)}
          mine={props.mine}
        />
        {call !== null && (
          <p class="otl-gamecall">
            {call.lead !== null && <b>{call.lead}</b>} {call.rest}
          </p>
        )}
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

/** How old an ESPN league's other scores are. */
export function asOfWords(asOf: string, now: number): string {
  const age = ageText(asOf, now).replace(" old", " ago");
  return `As of ${age}, when your league was last read on ESPN.`;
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
  const before = props.around.before ?? false;
  return (
    <details class="ots-card otl-otherscores">
      <summary>Around the league</summary>
      {before && (
        <p class="otl-note">How this week's games are projected, with the lineups set now.</p>
      )}
      {asOf !== null && <p class="otl-note">{asOfWords(asOf, props.now)}</p>}
      {games.length > 0 && (
        <ul class="otl-teams otl-games">
          {games.map((game) => (
            <Game key={game.first.teamId} game={game} mine={mine} before={before} />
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
