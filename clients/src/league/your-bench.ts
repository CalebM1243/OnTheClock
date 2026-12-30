/** Your players beside the free ones (#3153): who stands where, in the free list's own two
 * numbers. Works out no number of its own. */
import type { FreePlayersAnswer, SidePlayerOut } from "../core/api.gen";
import { asShown, shownPoints } from "./counted";
import type { FreeOrder } from "./free-groups";

export interface BenchRow {
  readonly side: SidePlayerOut;
  /** In the order chosen; null: we don't rate him. */
  readonly points: number | null;
  /** The best free player at his position, and whether that one has more. */
  readonly free: { readonly side: SidePlayerOut; readonly points: number } | null;
  readonly better: boolean;
}

export interface Bench {
  readonly bench: readonly BenchRow[];
  readonly starters: readonly BenchRow[];
  /** In IR or taxi slots: dropping one frees no bench spot. */
  readonly reserve: readonly BenchRow[];
}

/** The number a side shows, to the tenth it is printed at. */
function number(side: SidePlayerOut, order: FreeOrder): number {
  const points = order === "ahead" ? side.ahead : shownPoints(asShown(side.player));
  return Number(points.toFixed(1));
}

/** The free player at `position` with the most in this order. This week nobody counts whose
 * game is over. */
function bestFree(
  answer: FreePlayersAnswer,
  position: string | null,
  order: FreeOrder,
): BenchRow["free"] {
  const found = (answer.best ?? [])
    .filter((side) => side.player.position === position)
    .filter((side) => order === "ahead" || (side.state !== "started" && side.state !== "bye"))
    .map((side) => ({ side, points: number(side, order) }))
    .sort((a, b) => b.points - a.points);
  return found[0] ?? null;
}

function rowOf(answer: FreePlayersAnswer, side: SidePlayerOut, order: FreeOrder): BenchRow {
  const points = side.player.unrated === true ? null : number(side, order);
  const free = bestFree(answer, side.player.position, order);
  return { side, points, free, better: points !== null && free !== null && free.points > points };
}

/** Least first, the other number settling a tie; those we don't rate last. */
function leastFirst(order: FreeOrder) {
  const other: FreeOrder = order === "week" ? "ahead" : "week";
  return (a: BenchRow, b: BenchRow): number =>
    (a.points ?? Infinity) - (b.points ?? Infinity) ||
    number(a.side, other) - number(b.side, other) ||
    a.side.player.name.localeCompare(b.side.player.name);
}

export function yourBench(
  answer: FreePlayersAnswer,
  starters: readonly string[],
  order: FreeOrder,
): Bench {
  const starts = new Set(starters);
  const rows = (answer.mine ?? [])
    .map((side) => rowOf(answer, side, order))
    .sort(leastFirst(order));
  const starting = (row: BenchRow): boolean => starts.has(row.side.player.playerId);
  return {
    bench: rows.filter((row) => !row.side.reserve && !starting(row)),
    starters: rows.filter((row) => !row.side.reserve && starting(row)),
    reserve: rows.filter((row) => row.side.reserve),
  };
}
