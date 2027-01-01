/**
 * The standings if this week's scores hold (issue #1982): the season card's records with the
 * week's scores added, which came with the lineup (`around`). Arithmetic only, no forecast.
 * Also the order of the race, which both views of the Standings page use.
 */
import type { AroundOut, LineupOut, LuckOut, LuckTeamOut } from "../core/api.gen";

/** Scores closer than this are equal, as the server counts them (luck/compute.py). */
const EQUAL = 1e-9;

/** The regular season taken where the card does not say: the usual 14 weeks. */
export const USUAL_WEEKS = 14;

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

export interface Held {
  /** The week whose scores are added. */
  readonly week: number;
  /** Every team as it would stand, in the order of the race. */
  readonly teams: readonly LuckTeamOut[];
  /** Places gained (lost when negative), by team number. */
  readonly moved: ReadonlyMap<number, number>;
}

/** Whether `week` could be added to the card: the next one, and still the regular season. */
export function canHold(luck: LuckOut, week: number, regularWeeks: number): boolean {
  return (
    luck.standingsDiffer !== true && week === Math.max(...luck.weeks) + 1 && week <= regularWeeks
  );
}

interface Score {
  readonly points: number;
  /** What the other side of its game has. */
  readonly against: number;
}

/** Every team's score this week, by team number; `null` unless each of the card's teams is
 * in a game with a score, or is one of the teams the answer lists as having no game. */
function scoresOf(luck: LuckOut, around: AroundOut): ReadonlyMap<number, Score> | null {
  // Teams ranked outside a game: the week's games aren't known, so no record can be added.
  if (around.ranked.length > 0 || around.games.length === 0) return null;
  const known = new Set(luck.teams.map((team) => team.team));
  const found = new Map<number, Score>();
  for (const { first, second } of around.games) {
    for (const [side, other] of [
      [first, second],
      [second, first],
    ] as const) {
      const team = Number(side.teamId);
      if (!known.has(team) || found.has(team)) return null;
      if (side.points === null || other.points === null) return null;
      found.set(team, { points: side.points, against: other.points });
    }
  }
  const without = known.size - found.size;
  if (without !== around.idle.length) return null;
  // The league's median needs every score, and a team without a game comes with none.
  return without > 0 && luck.medianGame === true ? null : found;
}

/** A team's record with one result more: 1 won, -1 lost, 0 tied. */
function withResult(team: LuckTeamOut, margin: number): LuckTeamOut {
  if (margin > EQUAL) return { ...team, wins: team.wins + 1 };
  if (margin < -EQUAL) return { ...team, losses: team.losses + 1 };
  return { ...team, ties: team.ties + 1 };
}

/** The middle score. Every team is in a game, so there is an even number of them. */
function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const half = sorted.length / 2;
  return ((sorted[half - 1] as number) + (sorted[half] as number)) / 2;
}

/** The standings if the scores hold; `null` where they can't be worked out. */
export function liveStandings(
  luck: LuckOut,
  lineup: Pick<LineupOut, "week" | "around" | "playoffs">,
  regularWeeks: number,
): Held | null {
  const { week, around, playoffs } = lineup;
  if (!around || around.before || playoffs) return null;
  if (!canHold(luck, week, regularWeeks)) return null;
  const scores = scoresOf(luck, around);
  if (scores === null) return null;
  const middle =
    luck.medianGame === true ? median([...scores.values()].map((s) => s.points)) : null;
  const after = luck.teams.map((team) => {
    const score = scores.get(team.team);
    if (score === undefined) return team;
    const played = withResult(team, score.points - score.against);
    const counted = middle === null ? played : withResult(played, score.points - middle);
    return {
      ...counted,
      pointsFor: team.pointsFor + score.points,
      pointsAgainst: team.pointsAgainst + score.against,
    };
  });
  const before = new Map(standingsOrder(luck.teams).map((team, at) => [team.team, at]));
  const teams = standingsOrder(after);
  const moved = new Map(teams.map((team, at) => [team.team, (before.get(team.team) ?? at) - at]));
  return { week, teams, moved };
}
