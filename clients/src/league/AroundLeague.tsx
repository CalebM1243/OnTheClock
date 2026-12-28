/** This week's other scores (issues #1428 and #1962), with who is likelier to win each game
 * still open; before the first kickoff, the forecasts alone. On a phone a row of score cards
 * after the starters (ScoreStrip.tsx), on a computer the full list, open. They came with the
 * lineup, so showing them asks for nothing. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import type { AroundOut, LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { callOf, leftText, score, winnerOf } from "./around-words";
import { BothContext } from "./both";
import { OnlyPages } from "./limit";
import { ageText } from "./load";
import { GameRows } from "./GameRows";
import { ScoreStrip, tilesOf } from "./ScoreStrip";
import { Figure, TeamRow } from "./TeamRow";

export const AROUND_CSS = `
.ots-frame .otl-otherscores > summary { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-otherscores > .otl-note { margin: 0 0 var(--ot-space-3); }
.otl-otherscores > :is(h3, .otl-idle) { margin: var(--ot-space-4) 0 0; }
.otl-gamecall { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otl-gamecall > b { color: var(--ot-text); font-weight: 600; }
.ots-frame .otl-seelineups { align-self: flex-start; min-height: 44px; margin-block: -8px; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
@media (min-width: 700px) { .otl-otherscores > .otl-games { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--ot-space-6); } .otl-games > li:nth-child(2) { border-top: 0; padding-top: 0; } }
`;

function Game(props: {
  readonly game: LeagueGameOut;
  readonly mine: number | null;
  /** Before the week's first kickoff: no scores yet, only the forecast. */
  readonly before: boolean;
}): JSX.Element {
  const { game } = props;
  const call = callOf(game);
  const both = useContext(BothContext);
  const own = [game.first, game.second].some((side) => Number(side.teamId) === props.mine);
  // My own game is read as mine; any other by its first team.
  const team = own ? undefined : game.first.teamId;
  return (
    <li data-game={game.first.teamId} tabIndex={-1}>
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
        {both !== null && (
          <button
            type="button"
            class="otl-seelineups"
            data-both-lineups={team ?? undefined}
            aria-label={`See lineups: ${game.first.name} and ${game.second.name}`}
            onClick={() => both.open(team)}
          >
            See lineups
          </button>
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
        <li key={team.teamId} data-game={team.teamId} tabIndex={-1}>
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
export function asOfWords(asOf: string, now: number, league = "your league"): string {
  const age = ageText(asOf, now).replace(" old", " ago");
  return `As of ${age}, when ${league} was last read on ESPN.`;
}

/** Before the first kickoff, and for an ESPN league, what the scores are. Over the row of
 * cards in a few words: This week on a phone holds little small print. */
function Notes(props: {
  readonly around: AroundOut;
  readonly now: number;
  readonly brief: boolean;
}): JSX.Element {
  const asOf = props.around.asOf ?? null;
  const age = asOf === null ? "" : ageText(asOf, props.now);
  return (
    <>
      {props.around.before && (
        <p class="otl-note">
          {props.brief
            ? "Projected from current lineups."
            : "How this week's games are projected, with the lineups set now."}
        </p>
      )}
      {asOf !== null && (
        <p class="otl-note">
          {props.brief
            ? `${age.charAt(0).toUpperCase()}${age.slice(1)}.`
            : asOfWords(asOf, props.now)}
        </p>
      )}
    </>
  );
}

/** Every game, the teams without a known opponent, and who is off. */
function Scores(props: { readonly around: AroundOut; readonly mine: number | null }): JSX.Element {
  const { games, ranked, idle } = props.around;
  const before = props.around.before ?? false;
  // The sample league (limit.ts) has no TV page to go to.
  const whole = useContext(OnlyPages) === null;
  return (
    <>
      {games.length > 0 && (
        <ul class="otl-teams otl-games">
          {games.map((game) => (
            <Game key={game.first.teamId} game={game} mine={props.mine} before={before} />
          ))}
        </ul>
      )}
      {ranked.length > 0 && (
        <>
          {games.length > 0 && <h3 class="otl-group">Other scores</h3>}
          <Ranked teams={ranked} mine={props.mine} />
        </>
      )}
      {idle.length > 0 && <p class="otl-note otl-idle">No game this week: {idle.join(", ")}.</p>}
      {whole && (
        <p class="otl-note">
          <a class="ot-btn" href="../sunday/">
            Put these games on a TV
          </a>
        </p>
      )}
    </>
  );
}

export function AroundLeague(props: {
  readonly around: AroundOut;
  /** My team's number on the platform. */
  readonly mine: string | undefined;
  readonly now: number;
  /** One column: the row of score cards, after the starters. */
  readonly short?: boolean;
}): JSX.Element {
  const { around } = props;
  const mine = props.mine ? Number(props.mine) : null;
  const scores = <Scores around={around} mine={mine} />;
  const tiles = tilesOf(around, mine);
  // Nothing but who is off (or my own game): not worth standing open.
  const brief = tiles.length > 0 && props.short === true;
  const notes = <Notes around={around} now={props.now} brief={brief} />;
  if (tiles.length === 0) {
    return (
      <details class="ots-card otl-otherscores">
        <summary>Around the league</summary>
        {notes}
        {scores}
      </details>
    );
  }
  if (props.short === true) {
    return (
      <ScoreStrip tiles={tiles} mine={mine} before={around.before ?? false} notes={notes}>
        {scores}
      </ScoreStrip>
    );
  }
  return (
    <section class="ots-card otl-otherscores" aria-labelledby="otl-around-title">
      <h2 id="otl-around-title">Around the league</h2>
      {notes}
      {scores}
    </section>
  );
}
