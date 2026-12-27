/**
 * The standings: every team's record, with its points for and against, in the order of the
 * race. The records are the ones the Luck page reads (the platform's own standings where
 * they differ from its weekly scores). It works nothing out but the order and games behind.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { LuckOut, LuckTeamOut, RegretOut } from "../core/api.gen";
import { NO_LUCK, NO_LUCK_SLEEPER, record } from "./Luck";
import { ordinal } from "../core/ordinal";
import { formWords, type NextGame, type SeasonGame, seasonGames } from "./season-games";
import { useNextGames } from "./use-next-games";
import { Icon } from "../site/Icon";
import { Stale } from "./Stale";
import { type RosterAsking, type Rosters, TeamRoster, useRosters } from "./TeamRoster";
import { Figure, TeamRow } from "./TeamRow";

type Label = (team: number) => string;

/** Wins, a tie counting half, as a share of games played; 0 before any. */
function share(team: LuckTeamOut): number {
  const games = team.wins + team.losses + team.ties;
  return games === 0 ? 0 : (team.wins + team.ties / 2) / games;
}

/** Best record first, then most points for: how both sites break a tie by default. */
export function standingsOrder(teams: readonly LuckTeamOut[]): LuckTeamOut[] {
  return [...teams].sort(
    (a, b) => share(b) - share(a) || b.pointsFor - a.pointsFor || a.team - b.team,
  );
}

/** How many games a team is behind another: half the gap in wins plus the gap in losses. */
export function gamesBehind(team: LuckTeamOut, leader: LuckTeamOut): number {
  return (leader.wins - team.wins + (team.losses - leader.losses)) / 2;
}

const behindWords = (games: number): string =>
  games <= 0 ? "level with first" : `${games} ${games === 1 ? "game" : "games"} behind`;

/** The same under a record, where there is room for a word or two. */
const backWords = (games: number): string => (games <= 0 ? "level" : `${games} back`);

const points = (value: number): string =>
  value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export function StandingsPanel(props: {
  readonly luck: LuckOut | null | undefined;
  readonly label: Label;
  readonly platform?: "sleeper" | "espn" | "yahoo";
  readonly mine?: number | null | undefined;
  /** How many teams make the playoffs, where the answer says. */
  readonly playoffTeams?: number | null | undefined;
  /** How to ask for the league's rosters; without it a team's row does not open. */
  readonly asking?: RosterAsking | undefined;
  /** The card's lineup figures, which hold every week's scores and opponents. */
  readonly regret?: RegretOut | null | undefined;
}): JSX.Element {
  const { luck, label } = props;
  if (luck === null || luck === undefined || luck.teams.length === 0)
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  const teams = standingsOrder(luck.teams);
  const leader = teams[0] as LuckTeamOut;
  const own = teams.findIndex((team) => team.team === props.mine);
  const cut = props.playoffTeams ?? null;
  const most = Math.max(...teams.map((team) => team.pointsFor), 1);
  const rosters = useRosters(props.asking);
  const games = seasonGames(props.regret);
  const next = useNextGames(props.asking);
  return (
    <div class="otl-page">
      {own !== -1 && (
        <Yours team={teams[own] as LuckTeamOut} place={own + 1} of={teams.length} leader={leader} />
      )}
      <section class="ots-card" aria-labelledby="otl-stand-title">
        <h2 id="otl-stand-title" data-page-heading>
          Standings after {luck.weeks.length} {luck.weeks.length === 1 ? "week" : "weeks"}
        </h2>
        <p class="otl-stand-heads" data-opens={props.asking !== undefined} aria-hidden="true">
          <span>Points for</span>
          <span>Points against</span>
          <span>Record</span>
        </p>
        <ol class="otl-teams otl-stand">
          {teams.map((team, at) => (
            <Row
              key={team.team}
              team={team}
              place={at + 1}
              name={label(team.team)}
              mine={team.team === props.mine}
              behind={at === 0 ? "first" : backWords(gamesBehind(team, leader))}
              share={Math.max(0, team.pointsFor) / most}
              cut={cut !== null && at === cut - 1 && at < teams.length - 1}
              rosters={props.asking === undefined ? undefined : rosters}
              games={games.get(team.team) ?? NO_GAMES}
              next={next.games.get(team.team)}
              onOpen={next.ask}
              label={label}
            />
          ))}
        </ol>
        <p class="otl-note">
          {cut !== null &&
            cut < teams.length &&
            `The line is under the last of the ${cut} playoff places. `}
          {props.asking !== undefined &&
            `Tap a team to see its ${games.size > 0 ? "games and " : ""}players. `}
          {games.size > 0 && "The letters are its last five results, newest last. "}
          Ordered by record, then by points for; your league's own tiebreak may differ. "2 back" is
          two games behind first. The bar is a team's points for against the league's most.
        </p>
      </section>
    </div>
  );
}

const NO_GAMES: readonly SeasonGame[] = [];

/** The last five results as letters, newest last. */
function Form(props: { readonly games: readonly SeasonGame[] }): JSX.Element | null {
  const last = props.games.slice(-5);
  if (last.length === 0) return null;
  return (
    <span class="otl-stand-form" role="img" aria-label={formWords(last)}>
      {last.map((game) => (
        <span key={game.week} data-result={game.result} aria-hidden="true">
          {game.result}
        </span>
      ))}
    </span>
  );
}

const VERB = { W: "Beat", L: "Lost to", T: "Tied" } as const;

/** Every game so far: the week, who it was against and the score. */
function Games(props: {
  readonly games: readonly SeasonGame[];
  readonly next: NextGame | undefined;
  readonly name: string;
  readonly label: Label;
}): JSX.Element | null {
  const { next } = props;
  if (props.games.length === 0 && next === undefined) return null;
  return (
    <ul class="otl-stand-games" aria-label={`${props.name}'s games`}>
      {props.games.map((game) => (
        <li key={game.week}>
          <span class="otl-stand-week">Week {game.week}</span>
          <span class="otl-stand-who2">
            <span data-result={game.result}>{VERB[game.result]}</span> {props.label(game.opponent)}
          </span>
          <span class="otl-stand-score">
            {points(game.points)}
            <span aria-hidden="true">–</span>
            <span class="otl-sr"> to </span>
            {points(game.against)}
          </span>
        </li>
      ))}
      {next !== undefined && (
        <li data-next>
          <span class="otl-stand-week">Week {next.week}</span>
          <span class="otl-stand-who2">Plays {props.label(next.opponent)}</span>
          <span class="otl-stand-score">next</span>
        </li>
      )}
    </ul>
  );
}

/** One team's line; with rosters to ask for, a button that opens its players under it. */
function Row(props: {
  readonly team: LuckTeamOut;
  readonly place: number;
  readonly name: string;
  readonly mine: boolean;
  readonly behind: string;
  /** Its points for, as a share of the league's most. */
  readonly share: number;
  readonly cut: boolean;
  readonly rosters: Rosters | undefined;
  readonly games: readonly SeasonGame[];
  readonly next: NextGame | undefined;
  /** Called when the row is opened, to read what only an opened row shows. */
  readonly onOpen: () => void;
  readonly label: Label;
}): JSX.Element {
  const { team, name, rosters } = props;
  const [open, setOpen] = useState(false);
  const line = (
    <TeamRow
      team={team.team}
      name={name}
      mine={props.mine}
      place={props.place}
      right={
        <span class="otl-stand-cols">
          {/* A laptop has room for the points in columns of their own. */}
          <span class="otl-stand-wide">
            {points(team.pointsFor)}
            <span class="otl-sr"> points for, </span>
          </span>
          <span class="otl-stand-wide">
            {points(team.pointsAgainst)}
            <span class="otl-sr"> against, </span>
          </span>
          <Figure under={props.behind}>{record(team.wins, team.losses, team.ties)}</Figure>
        </span>
      }
    >
      <span class="otl-meter" data-mine={props.mine ? "" : undefined}>
        <span style={{ width: `${props.share * 100}%` }} />
      </span>
      <span class="otl-team-sub otl-stand-sub">
        <span class="otl-stand-pts">
          <span>{points(team.pointsFor)} for</span>{" "}
          <span>{points(team.pointsAgainst)} against</span>
        </span>
        <Form games={props.games} />
      </span>
    </TeamRow>
  );
  if (rosters === undefined) return <li data-cut={props.cut}>{line}</li>;
  const toggle = (): void => {
    if (!open) {
      rosters.ask();
      props.onOpen();
    }
    setOpen(!open);
  };
  return (
    <li data-cut={props.cut} data-opens>
      <button type="button" class="otl-stand-row" aria-expanded={open} onClick={toggle}>
        {line}
        <Icon name="chevron-right" size={16} />
      </button>
      {open && (
        <div class="otl-stand-roster">
          <Games games={props.games} next={props.next} name={name} label={props.label} />
          <div>
            <TeamRoster team={team.team} name={name} rosters={rosters} />
          </div>
        </div>
      )}
    </li>
  );
}

function Yours(props: {
  readonly team: LuckTeamOut;
  readonly place: number;
  readonly of: number;
  readonly leader: LuckTeamOut;
}): JSX.Element {
  const { team, place, leader } = props;
  const games = gamesBehind(team, leader);
  return (
    <section class="ots-card otl-leadcard otl-stand-you" aria-labelledby="otl-stand-you">
      <h2 id="otl-stand-you">Your place</h2>
      <p class="otl-stand-place">
        <strong>{ordinal(place)}</strong> <span>of {props.of}</span>
      </p>
      <p class="otl-team-sub">
        {record(team.wins, team.losses, team.ties)}
        {place === 1 ? ", in first" : `, ${behindWords(games)}`} · {points(team.pointsFor)} points
        for
      </p>
    </section>
  );
}
