/**
 * The finished draft as a board (issue #2310): a column for each team, a row for each
 * round (in an auction each team's players in the order it bought them). The draft report
 * says each pick's overall number and team, not its column, so the column is read from
 * the round's order, which runs one way or the other.
 */
import type { SeasonDraftPick, SeasonDraftReport } from "../core/api.gen";

export interface Column {
  readonly team: number;
  readonly grade: string;
}

export interface Board {
  readonly columns: readonly Column[];
  /** `rows[r][c]`; `undefined` where no pick was made. */
  readonly rows: readonly (readonly (SeasonDraftPick | undefined)[])[];
  /** Picks in the order they were made. */
  readonly order: readonly SeasonDraftPick[];
}

type Rows = (SeasonDraftPick | undefined)[][];

const grid = (rows: number, columns: number): Rows =>
  Array.from({ length: rows }, () => Array.from({ length: columns }, () => undefined));

/** His place in the round, 0 first. */
function inRound(pick: SeasonDraftPick, teams: number): number {
  const place = pick.pickNo - (pick.round - 1) * teams - 1;
  return place >= 0 && place < teams ? place : (pick.pickNo - 1) % teams;
}

/** The team most picks of each column belong to. */
function owners(cells: Rows, columns: number): number[] {
  return Array.from({ length: columns }, (_, column) => {
    const count = new Map<number, number>();
    for (const row of cells) {
      const team = row[column]?.team;
      if (team !== undefined) count.set(team, (count.get(team) ?? 0) + 1);
    }
    return [...count].sort((a, b) => b[1] - a[1])[0]?.[0] ?? -1;
  });
}

/** Snake and third-round reversal alike: each round runs whichever way puts more picks
 * under the team that had the column in round 1. */
function snakeRows(picks: readonly SeasonDraftPick[], teams: number): Rows {
  const rounds = Math.max(0, ...picks.map((p) => p.round));
  const first = new Map(picks.filter((p) => p.round === 1).map((p) => [inRound(p, teams), p.team]));
  const rows = grid(rounds, teams);
  rows.forEach((row, i) => {
    const made = picks.filter((p) => p.round === i + 1);
    const column = (p: SeasonDraftPick, back: boolean): number =>
      back ? teams - 1 - inRound(p, teams) : inRound(p, teams);
    const matches = (back: boolean): number =>
      made.filter((p) => first.get(column(p, back)) === p.team).length;
    const forward = matches(false);
    const backward = matches(true);
    // A round traded so much that neither way matches follows the plain snake.
    const back = i > 0 && (backward === forward ? i % 2 === 1 : backward > forward);
    for (const pick of made) place(row, column(pick, back), pick);
  });
  return rows;
}

/** Into his cell, or the next free one where the numbers put two in the same. */
function place(row: (SeasonDraftPick | undefined)[], column: number, pick: SeasonDraftPick): void {
  const free = row[column] === undefined ? column : row.findIndex((cell) => cell === undefined);
  if (free >= 0) row[free] = pick;
  else row.push(pick);
}

function auctionRows(picks: readonly SeasonDraftPick[], teams: readonly number[]): Rows {
  const bought = teams.map((team) => picks.filter((p) => p.team === team));
  const rows = grid(Math.max(0, ...bought.map((b) => b.length)), teams.length);
  bought.forEach((list, column) => {
    list.forEach((pick, i) => {
      const row = rows[i];
      if (row !== undefined) row[column] = pick;
    });
  });
  return rows;
}

export function resultBoard(report: SeasonDraftReport): Board {
  const order = [...report.picks].sort((a, b) => a.pickNo - b.pickNo);
  const auction = report.kind === "auction";
  const bidders = [...new Set(order.map((p) => p.team))].sort((a, b) => a - b);
  const rows = auction
    ? auctionRows(order, bidders)
    : snakeRows(order, Math.max(report.teams, bidders.length, 1));
  const columns = auction ? bidders : owners(rows, rows[0]?.length ?? 0);
  return {
    columns: columns.map((team) => ({
      team,
      grade: report.teamDrafts.find((t) => t.team === team)?.grade ?? "",
    })),
    rows,
    order,
  };
}

/** A pick that is colored: rated, and not kept. */
export const judged = (pick: SeasonDraftPick): boolean => !pick.keeper && pick.unrated !== true;

/** The biggest gap either way, which the five colors are measured against. */
export function widest(picks: readonly SeasonDraftPick[]): number {
  return Math.max(1, ...picks.filter(judged).map((p) => Math.abs(p.over)));
}

/** 0 clear loss, 1 loss, 2 about usual, 3 gain, 4 clear gain; `null`: not colored. */
export function step(pick: SeasonDraftPick, scale: number): 0 | 1 | 2 | 3 | 4 | null {
  if (!judged(pick)) return null;
  const share = pick.over / scale;
  if (share < -0.5) return 0;
  if (share < -0.15) return 1;
  if (share <= 0.15) return 2;
  return share <= 0.5 ? 3 : 4;
}

/** The pick numbers of the best and worst few, which stand out once the board is whole. */
export function standouts(picks: readonly SeasonDraftPick[], few = 3): ReadonlySet<number> {
  const rated = picks.filter(judged).sort((a, b) => b.over - a.over);
  const best = rated.filter((p) => p.over > 0).slice(0, few);
  const worst = rated.filter((p) => p.over < 0).slice(-few);
  return new Set([...best, ...worst].map((p) => p.pickNo));
}
