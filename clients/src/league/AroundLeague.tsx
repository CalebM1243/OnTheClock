/** This week's other scores (issues #1428 and #1962), with who is likelier to win each game
 * still open; before the first kickoff, the forecasts alone. On a phone a row of score cards
 * after the starters (ScoreStrip.tsx), on a computer the full list, open. They came with the
 * lineup, so showing them asks for nothing. */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { percent } from "../core/format";
import type { AroundOut, LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { chanceOf, leftText, score, stateOf, winnerOf } from "./around-words";
import { BothContext } from "./both";
import { OnlyPages } from "./limit";
import { ageText } from "./load";
import { TeamDisc } from "../site/TeamDisc";
import { ScoreStrip, tilesOf } from "./ScoreStrip";
import { TeamTap } from "./TeamTap";
import { Figure, TeamRow } from "./TeamRow";

export const AROUND_CSS = `
.ots-frame .otl-otherscores > summary { color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otl-otherscores > .otl-note { margin: 0 0 var(--ot-space-3); }
.otl-otherscores > :is(h3, .otl-idle) { margin: var(--ot-space-4) 0 0; }
.otl-otherscores .otl-games { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); }
.otl-otherscores .otl-games > li { position: relative; display: flex; flex-direction: column; align-items: stretch; gap: var(--ot-space-2); min-height: 0; padding: var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-raised); }
.otl-otherscores .otl-games > li[data-mine] { border-color: var(--ot-accent-mark); }
.otl-gamehead { display: flex; flex-wrap: wrap; align-items: center; min-height: 20px; gap: 0 var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-gamehead > b { color: var(--ot-text); font-weight: 700; }
.otl-panel .otl-gameside { display: flex; flex-wrap: nowrap; align-items: center; gap: var(--ot-space-2); }
.otl-sidewords { display: flex; flex-direction: column; flex: 1; min-width: 0; gap: 2px; }
.otl-panel .otl-sidewords > .otl-team-name { flex: none; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; line-height: 1.2; }
.otl-sidesmall { color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-sideodds { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-sideodds > span:last-child { min-width: 7.5em; white-space: nowrap; }
.otl-winbar { flex: 0 1 12rem; height: 5px; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
.otl-winbar > span { display: block; height: 100%; background: var(--ot-muted); }
.otl-gameside[data-favored="true"] .otl-winbar > span { background: var(--ot-accent-mark); }
.otl-gameside[data-favored="true"] .otl-sideodds { color: var(--ot-text); font-weight: 600; }
.otl-panel .otl-gameside > .otl-fig-num { flex: none; }
.otl-panel .otl-gameside:is([data-lost="true"], [data-behind="true"]) > .otl-fig-num { color: var(--ot-muted); font-weight: 500; }
.otl-panel .otl-gameside[data-lost="true"] .otl-team-name { color: var(--ot-muted); font-weight: 500; }
.otl-panel .otl-gameside[data-forecast="true"] > .otl-fig-num { color: var(--ot-muted); }
.ots-frame .otl-seelineups { min-height: 44px; margin: -12px 0 -12px auto; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
/* The whole panel is the button's touch area. */
.ots-frame .otl-seelineups::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-md); }
.ots-frame .otl-games > li:hover { border-color: var(--ot-link); }
.otl-games + .otl-note { margin-top: var(--ot-space-4); }
@media (min-width: 700px) { .otl-otherscores .otl-games { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (forced-colors: active) { .otl-winbar > span { background: CanvasText; } }
`;

/** Under a team's name while the week runs: who is left and where its score is headed, or
 * "Won". */
function smallWords(side: TeamScoreOut, winner: number | null, chance: number | null): string {
  if (winner !== null) return winner === Number(side.teamId) ? "Won" : "";
  const words = [leftText(side)];
  const ends = side.projected ?? null;
  if (chance !== null && side.left !== 0 && ends !== null) words.push(`proj ${ends.toFixed(1)}`);
  return words.filter((word) => word !== null).join(" · ");
}

/** A side's score; before kickoff there is none, only where one is headed. */
function shownPoints(side: TeamScoreOut, before: boolean): string | null {
  return before ? (side.projected?.toFixed(1) ?? null) : score(side.points);
}

/** A side's chance to win as a meter with its number beside it. */
function Odds(props: { readonly chance: number }): JSX.Element {
  return (
    <span class="otl-sideodds">
      <span class="otl-winbar" aria-hidden="true">
        <span style={{ width: `${props.chance * 100}%` }} />
      </span>
      <span>{percent(props.chance)} to win</span>
    </span>
  );
}

/** One team of a game: its name over who is left, its projection and its chance, and its
 * score. Before the first kickoff the projection stands where the score will. */
export function Side(props: {
  readonly game: LeagueGameOut;
  readonly side: TeamScoreOut;
  readonly mine: number | null;
  readonly before: boolean;
  /** The disc opens the team's view. */
  readonly opens?: boolean;
}): JSX.Element {
  const { game, side, before } = props;
  const Disc = props.opens === true ? TeamTap : TeamDisc;
  const other = side === game.first ? game.second : game.first;
  const winner = winnerOf(game);
  const chance = chanceOf(game, side);
  const small = before ? "" : smallWords(side, winner, chance);
  const points = shownPoints(side, before);
  return (
    <span
      class={props.opens === true ? "otl-gameside ot-taps" : "otl-gameside"}
      data-lost={winner !== null && winner !== Number(side.teamId)}
      data-behind={!before && (side.points ?? Infinity) < (other.points ?? -Infinity)}
      data-forecast={before}
      data-favored={(chance ?? 0) > (chanceOf(game, other) ?? 1)}
    >
      <Disc
        team={Number(side.teamId)}
        name={side.name}
        mine={Number(side.teamId) === props.mine}
        size="m"
      />
      <span class="otl-sidewords">
        <span class="otl-team-name">{side.name}</span>{" "}
        {small !== "" && <span class="otl-sidesmall">{small}</span>}{" "}
        {chance !== null && <Odds chance={chance} />}
      </span>{" "}
      {points !== null && <span class="otl-fig-num">{points}</span>}
    </span>
  );
}

function Game(props: {
  readonly game: LeagueGameOut;
  readonly mine: number | null;
  /** Before the week's first kickoff: no scores yet, only the forecast. */
  readonly before: boolean;
}): JSX.Element {
  const { game } = props;
  const both = useContext(BothContext);
  const own = [game.first, game.second].some((side) => Number(side.teamId) === props.mine);
  // My own game is read as mine; any other by its first team.
  const team = own ? undefined : game.first.teamId;
  const state = stateOf(game, props.before);
  return (
    <li
      class="otl-panel"
      data-game={game.first.teamId}
      data-mine={own ? "" : undefined}
      tabIndex={-1}
    >
      <div class="otl-gamehead">
        {own && <b>Your game</b>} {state !== null && <span>{state}</span>}{" "}
        {both !== null && (
          <button
            type="button"
            class="otl-seelineups"
            data-both-lineups={team ?? undefined}
            aria-label={`See lineups: ${game.first.name} and ${game.second.name}`}
            onClick={() => both.open(team)}
          >
            See lineups ›
          </button>
        )}
      </div>
      {[game.first, game.second].map((side) => (
        <Side key={side.teamId} game={game} side={side} mine={props.mine} before={props.before} />
      ))}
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
