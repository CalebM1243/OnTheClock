/**
 * Every team's record with every other team's schedule (issue #2302): its own score each
 * week against whoever the other team played. A week the other team played this one, it
 * plays that team, as it did. From the season card's figures; nothing is asked anew.
 */
import type { TransactionCard } from "../core/api.gen";
import { seasonGames, type SeasonGame } from "./season-games";

export interface Record3 {
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
}

export interface Swaps {
  readonly teams: readonly number[];
  /** `records.get(team).get(owner)`: `team`'s record with `owner`'s schedule. */
  readonly records: ReadonlyMap<number, ReadonlyMap<number, Record3>>;
  readonly median: boolean;
  /** Some team had no game in a week, so some records have fewer games. */
  readonly uneven: boolean;
}

/** Under half the smallest gap between a score and a median of two-decimal scores. */
const SAME = 0.001;

type Weeks = Map<number, Map<number, SeasonGame>>;

function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const half = sorted.length >> 1;
  const upper = sorted[half] ?? 0;
  return sorted.length % 2 === 1 ? upper : ((sorted[half - 1] ?? 0) + upper) / 2;
}

/** Each team's score in each of the `weeks`, played or not. */
function scoresOf(card: TransactionCard, weeks: ReadonlySet<number>) {
  const scores = new Map<number, Map<number, number>>();
  for (const team of card.regret?.teams ?? [])
    scores.set(
      team.team,
      new Map(team.weeks.filter((w) => weeks.has(w.week)).map((w) => [w.week, w.actual])),
    );
  return scores;
}

function outcome(points: number, against: number): keyof Record3 {
  if (Math.abs(points - against) < SAME) return "ties";
  return points > against ? "wins" : "losses";
}

function recordOf(
  team: number,
  owner: number,
  games: Weeks,
  scores: ReadonlyMap<number, ReadonlyMap<number, number>>,
  middles: ReadonlyMap<number, number>,
): Record3 {
  const total = { wins: 0, losses: 0, ties: 0 };
  for (const [week, points] of scores.get(team) ?? []) {
    const middle = middles.get(week);
    if (middle !== undefined) total[outcome(points, middle)]++;
    const game = games.get(owner)?.get(week);
    if (game === undefined) continue;
    const against = game.opponent === team ? scores.get(owner)?.get(week) : game.against;
    if (against !== undefined) total[outcome(points, against)]++;
  }
  return total;
}

/** `null` without opponents (guillotine leagues among them) or without a played week. */
export function swapsOf(card: TransactionCard): Swaps | null {
  const weeks = new Set(card.luck?.weeks);
  const found = seasonGames(card.regret);
  const games: Weeks = new Map(
    [...found].map(([team, list]) => [
      team,
      new Map(list.filter((g) => weeks.has(g.week)).map((g) => [g.week, g])),
    ]),
  );
  const teams = [...games.keys()]
    .filter((t) => (games.get(t)?.size ?? 0) > 0)
    .sort((a, b) => a - b);
  if (teams.length < 2) return null;
  const scores = scoresOf(card, weeks);
  const medianGame = card.luck?.medianGame === true;
  const middles = new Map<number, number>();
  if (medianGame)
    for (const week of weeks) {
      const all = [...scores.values()].flatMap((byWeek) => byWeek.get(week) ?? []);
      if (all.length > 0) middles.set(week, median(all));
    }
  const records = new Map(
    teams.map((team) => [
      team,
      new Map(teams.map((owner) => [owner, recordOf(team, owner, games, scores, middles)])),
    ]),
  );
  const uneven = teams.some((t) => (games.get(t)?.size ?? 0) < weeks.size);
  return { teams, records, median: medianGame, uneven };
}

export function share(r: Record3): number {
  const played = r.wins + r.losses + r.ties;
  return played === 0 ? 0 : (r.wins + r.ties / 2) / played;
}

export interface Under {
  readonly owner: number;
  readonly record: Record3;
}

/** `team`'s record under every schedule, the best first. */
export function schedulesFor(swaps: Swaps, team: number): Under[] {
  return [...(swaps.records.get(team) ?? [])]
    .map(([owner, record]) => ({ owner, record }))
    .sort((a, b) => share(b.record) - share(a.record) || b.record.wins - a.record.wins);
}
