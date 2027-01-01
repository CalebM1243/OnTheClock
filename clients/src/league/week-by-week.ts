/** Week by week (issue #2305): the table as it stood after each week, worked out from the
 * scores the League page already has. */
import type { LuckOut, LuckTeamOut, RegretOut } from "../core/api.gen";
import { standingsOrder } from "./live-standings";
import { seasonGames, type SeasonGame } from "./season-games";

export interface Cell {
  readonly score: number;
  /** 1 for the week's best score. */
  readonly rank: number;
  readonly result: SeasonGame["result"] | null;
}

export interface Season {
  readonly weeks: readonly number[];
  /** The table after each week, best first; empty where it can't be rebuilt. */
  readonly tables: readonly (readonly LuckTeamOut[])[];
  /** Every team's score of every week, by team number then week number. */
  readonly scores: ReadonlyMap<number, ReadonlyMap<number, Cell>>;
}

function medianOf(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const half = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1
    ? (sorted[half] as number)
    : ((sorted[half - 1] as number) + (sorted[half] as number)) / 2;
}

function scoresOf(regret: RegretOut, weeks: readonly number[]): Season["scores"] {
  const games = seasonGames(regret);
  const out = new Map(regret.teams.map((t) => [t.team, new Map<number, Cell>()]));
  for (const week of weeks) {
    const played = regret.teams.flatMap((t) => {
      const found = t.weeks.find((w) => w.week === week);
      return found === undefined ? [] : [{ team: t.team, score: found.actual }];
    });
    for (const { team, score } of played) {
      out.get(team)?.set(week, {
        score,
        rank: 1 + played.filter((other) => other.score > score).length,
        result: games.get(team)?.find((g) => g.week === week)?.result ?? null,
      });
    }
  }
  return out;
}

type Tally = { wins: number; losses: number; ties: number; pointsFor: number };

function count(tally: Tally, result: SeasonGame["result"] | null): void {
  if (result === "W") tally.wins += 1;
  else if (result === "L") tally.losses += 1;
  else if (result === "T") tally.ties += 1;
}

/** Adds one week to every team's tally; a median league counts a second result. */
function addWeek(
  tallies: ReadonlyMap<number, Tally>,
  scores: Season["scores"],
  week: number,
  median: boolean,
): void {
  const middle = medianOf([...scores.values()].flatMap((own) => own.get(week)?.score ?? []));
  for (const [team, tally] of tallies) {
    const cell = scores.get(team)?.get(week);
    if (cell === undefined) continue;
    tally.pointsFor += cell.score;
    count(tally, cell.result);
    if (median) count(tally, cell.score > middle ? "W" : cell.score < middle ? "L" : "T");
  }
}

const sameRecord = (a: Tally, b: LuckTeamOut): boolean =>
  a.wins === b.wins && a.losses === b.losses && a.ties === b.ties;

function tablesOf(luck: LuckOut, scores: Season["scores"]): Season["tables"] {
  const tallies = new Map<number, Tally>(
    luck.teams.map((t) => [t.team, { wins: 0, losses: 0, ties: 0, pointsFor: 0 }]),
  );
  const tables = luck.weeks.map((week) => {
    addWeek(tallies, scores, week, luck.medianGame === true);
    return standingsOrder(luck.teams.map((t) => ({ ...t, ...(tallies.get(t.team) as Tally) })));
  });
  const rebuilt =
    luck.standingsDiffer !== true &&
    luck.teams.every((t) => sameRecord(tallies.get(t.team) as Tally, t));
  // The last week is the Standings page itself, points for and all.
  return rebuilt ? [...tables.slice(0, -1), standingsOrder(luck.teams)] : [];
}

export function season(luck: LuckOut, regret: RegretOut): Season {
  const weeks = [...luck.weeks].sort((a, b) => a - b);
  const scores = scoresOf(regret, weeks);
  return { weeks, scores, tables: tablesOf({ ...luck, weeks }, scores) };
}

/** A team's place (1 is first) after each week. */
export function places(tables: Season["tables"], team: number): number[] {
  return tables.map((table) => table.findIndex((t) => t.team === team) + 1);
}

/** The one thing to say about your own season, or null without a table. */
export function finding(
  made: Season,
  mine: number | null,
  ordinal: (n: number) => string,
): string | null {
  if (mine === null || made.tables.length === 0) return null;
  const own = places(made.tables, mine);
  const led = own.filter((place) => place === 1).length;
  if (led > 0) return `You led the league after ${led} of ${own.length} weeks.`;
  const best = Math.min(...own.filter((place) => place > 0));
  if (!Number.isFinite(best)) return null;
  return `Your best place: ${ordinal(best)}, after week ${made.weeks[own.indexOf(best)]}.`;
}
