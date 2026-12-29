/**
 * The playoffs drawn as a bracket (issue #2037): a column a round on a computer, joined by
 * lines; on a phone one round at a time, opening on the round being played. A screen reader
 * hears a list of rounds with each game in a sentence; the drawing is hidden from it.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type {
  BracketGameOut,
  BracketRoundOut,
  BracketSideOut,
  PlayoffOdds as Odds,
} from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";
import { teamLabel, teamLabelFor } from "./names";
import { percent } from "./oddsChart";
import { gamePts } from "./pts";
import { useTwoColumns } from "./two-columns";

/** The bracket on the page's first card, once the playoffs have started. */
export function Bracket(props: {
  readonly odds: Odds;
  /** Every round at once, as on paper: the yearbook. */
  readonly whole?: boolean;
}): JSX.Element | null {
  const { odds } = props;
  const rounds = odds.bracket?.rounds ?? [];
  const playing = rounds.findIndex((round) => round.current);
  const [chosen, setChosen] = useState<number | null>(null);
  const wide = useTwoColumns();
  if (rounds.length === 0) return null;
  const shown = Math.min(chosen ?? (playing < 0 ? rounds.length - 1 : playing), rounds.length - 1);
  const reseed = odds.bracket?.reseed === true;
  return (
    <div class="otl-br">
      <Champion odds={odds} final={rounds[rounds.length - 1]} />
      {!wide && !props.whole && (
        <div class="otl-platforms otl-br-pick" role="group" aria-label="Rounds">
          {rounds.map((round, i) => (
            <button
              key={round.name}
              type="button"
              aria-pressed={i === shown}
              onClick={() => setChosen(i)}
            >
              {capital(round.name)}
            </button>
          ))}
        </div>
      )}
      <ol
        aria-label="Playoff bracket"
        class="otl-br-rounds"
        data-wide={wide ? "" : undefined}
        data-reseed={reseed || undefined}
      >
        {rounds.map((round, i) => (
          <Round
            key={round.name}
            odds={odds}
            round={round}
            before={reseed ? undefined : rounds[i - 1]}
            hidden={!wide && !props.whole && i !== shown}
          />
        ))}
      </ol>
      {reseed && rounds.some(hasUnknown) && <p class="otl-note">Best seed left plays the worst.</p>}
    </div>
  );
}

function capital(name: string): string {
  return name.charAt(0).toUpperCase() + name.slice(1);
}

const hasUnknown = (round: BracketRoundOut): boolean =>
  round.games.some((g) => g.a.team === null || g.b?.team === null);

/** "Week 16", "Weeks 16 and 17", and how far a two-week round has got. */
function weeksText(round: BracketRoundOut): string {
  const [first, ...rest] = round.weeks;
  const last = rest[rest.length - 1];
  if (last === undefined) return `Week ${first ?? ""}`;
  const half = round.weeksPlayed === 1 ? ", after week 1 of 2" : "";
  return `Weeks ${first} and ${last}${half}`;
}

/** The winner of the last game, over the bracket once it is played. */
function Champion(props: {
  readonly odds: Odds;
  readonly final: BracketRoundOut | undefined;
}): JSX.Element | null {
  const { odds, final } = props;
  const team = final?.games.length === 1 ? final.games[0]?.winner : null;
  if (team === null || team === undefined) return null;
  const mine = team === odds.mine;
  return (
    <p class="otl-br-champion">
      <TeamTap team={team} name={teamLabel(odds.teamNames, team)} mine={mine} size="m" alone />
      <span>
        <span class="otl-br-small">Champion</span>
        <strong>{teamLabelFor(odds.teamNames, team, odds.mine)}</strong>
      </span>
    </p>
  );
}

function Round(props: {
  readonly odds: Odds;
  readonly round: BracketRoundOut;
  /** The round before, where its games feed this one's in order. */
  readonly before: BracketRoundOut | undefined;
  readonly hidden: boolean;
}): JSX.Element {
  const { odds, round, before } = props;
  const paired = before !== undefined && before.games.length === 2 * round.games.length;
  return (
    <li class={props.hidden ? "otl-br-round ot-sr" : "otl-br-round"}>
      <h3 class="otl-br-head">
        <span>{capital(round.name)}</span> <span class="otl-br-small">{weeksText(round)}</span>
      </h3>
      <ol class="otl-br-games" data-joined={paired ? "" : undefined}>
        {round.games.map((game, i) => (
          <Game key={i} odds={odds} game={game} />
        ))}
      </ol>
    </li>
  );
}

function Game(props: { readonly odds: Odds; readonly game: BracketGameOut }): JSX.Element {
  const { odds, game } = props;
  const { a, b, winner } = game;
  const mine = odds.mine !== null && (a.team === odds.mine || b?.team === odds.mine);
  const points =
    a.points !== null && b !== null && b.points !== null ? gamePts(a.points, b.points) : null;
  return (
    <li class="otl-br-slot">
      <p class="ot-sr">{sentence(odds, game, points)}</p>
      <div class="otl-br-game" data-mine={mine ? "" : undefined} aria-hidden="true">
        {mine && <span class="otl-br-you">You</span>}
        <Side odds={odds} side={a} points={points?.[0]} winner={winner} bye={b === null} />
        {b === null ? (
          <div class="otl-br-side otl-br-bye">Bye</div>
        ) : (
          <Side odds={odds} side={b} points={points?.[1]} winner={winner} />
        )}
      </div>
    </li>
  );
}

function Side(props: {
  readonly odds: Odds;
  readonly side: BracketSideOut;
  readonly points: string | undefined;
  readonly winner: number | null;
  readonly bye?: boolean;
}): JSX.Element {
  const { odds, side, points, winner } = props;
  const { team } = side;
  if (team === null) {
    return <div class="otl-br-side otl-br-unknown">{unknown(odds, side)}</div>;
  }
  const result = winner === null || props.bye === true ? undefined : winner === team;
  return (
    <div class="otl-br-side" data-won={result === undefined ? undefined : String(result)}>
      <span class="otl-br-seed">{side.seed}</span>
      <TeamDisc
        team={team}
        name={teamLabel(odds.teamNames, team)}
        mine={team === odds.mine}
        size="s"
      />
      <span class="otl-br-name">{teamLabel(odds.teamNames, team)}</span>
      <span class="otl-br-figs">
        {points !== undefined && <span class="otl-br-points">{points}</span>}
        {side.chance !== null && <span class="otl-br-chance">{percent(side.chance)}</span>}
      </span>
    </div>
  );
}

function unknown(odds: Odds, side: BracketSideOut): string {
  const [a, b] = side.either;
  if (a === undefined || b === undefined) return "To be decided";
  const name = (team: number): string => teamLabelFor(odds.teamNames, team, odds.mine);
  return `Winner of ${name(a)} and ${name(b)}`;
}

/** One side as a sentence names it: "Night Owls, seed 2". */
function spoken(odds: Odds, side: BracketSideOut): string {
  if (side.team === null) return unknown(odds, side);
  const name = teamLabelFor(odds.teamNames, side.team, odds.mine);
  return side.seed === null ? name : `${name}, seed ${side.seed}`;
}

/** A game in words, with the whole names the drawing may cut short. */
function sentence(
  odds: Odds,
  game: BracketGameOut,
  points: readonly [string, string] | null,
): string {
  const { a, b, winner } = game;
  if (b === null) return `${spoken(odds, a)}, has a bye.`;
  if (winner !== null) {
    const [won, lost] = winner === a.team ? [a, b] : [b, a];
    const [high, low] = points === null ? [] : winner === a.team ? points : [points[1], points[0]];
    const score = high === undefined ? "" : `, ${high} to ${low}`;
    return `${spoken(odds, won)}, beat ${spoken(odds, lost)}${score}.`;
  }
  const soFar = points === null ? "" : ` So far ${points[0]} to ${points[1]}.`;
  const chance =
    a.chance === null || a.team === null
      ? ""
      : ` ${teamLabelFor(odds.teamNames, a.team, odds.mine)} has a ${percent(a.chance)} chance to win.`;
  return `${spoken(odds, a)}, against ${spoken(odds, b)}.${soFar}${chance}`;
}
