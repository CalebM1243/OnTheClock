/**
 * The standings: every team's record, with its points for and against, in the order of the
 * race. The records are the ones the Luck page reads (the platform's own standings where
 * they differ from its weekly scores). It works nothing out but the order and games behind.
 */
import type { JSX } from "preact";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import { NO_LUCK, NO_LUCK_SLEEPER, record } from "./Luck";
import { ordinal } from "../core/ordinal";
import { Stale } from "./Stale";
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
}): JSX.Element {
  const { luck, label } = props;
  if (luck === null || luck === undefined || luck.teams.length === 0)
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  const teams = standingsOrder(luck.teams);
  const leader = teams[0] as LuckTeamOut;
  const own = teams.findIndex((team) => team.team === props.mine);
  const cut = props.playoffTeams ?? null;
  const most = Math.max(...teams.map((team) => team.pointsFor), 1);
  return (
    <div class="otl-page">
      {own !== -1 && (
        <Yours team={teams[own] as LuckTeamOut} place={own + 1} of={teams.length} leader={leader} />
      )}
      <section class="ots-card" aria-labelledby="otl-stand-title">
        <h2 id="otl-stand-title" data-page-heading>
          Standings after {luck.weeks.length} {luck.weeks.length === 1 ? "week" : "weeks"}
        </h2>
        <ol class="otl-teams otl-stand">
          {teams.map((team, at) => (
            <li key={team.team} data-cut={cut !== null && at === cut - 1 && at < teams.length - 1}>
              <TeamRow
                team={team.team}
                name={label(team.team)}
                mine={team.team === props.mine}
                place={at + 1}
                right={
                  <Figure under={at === 0 ? "first" : backWords(gamesBehind(team, leader))}>
                    {record(team.wins, team.losses, team.ties)}
                  </Figure>
                }
              >
                <span class="otl-meter" data-mine={team.team === props.mine ? "" : undefined}>
                  <span style={{ width: `${(Math.max(0, team.pointsFor) / most) * 100}%` }} />
                </span>
                <span class="otl-team-sub otl-stand-pts">
                  <span>{points(team.pointsFor)} for</span>{" "}
                  <span>{points(team.pointsAgainst)} against</span>
                </span>
              </TeamRow>
            </li>
          ))}
        </ol>
        <p class="otl-note">
          {cut !== null &&
            cut < teams.length &&
            `The line is under the last of the ${cut} playoff places. `}
          Ordered by record, then by points for; your league's own tiebreak may differ. "2 back" is
          two games behind first. The bar is a team's points for against the league's most.
        </p>
      </section>
    </div>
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
