/** The grid's own sums: what it sorts by, how dark a number is, and the words of a cell. */
import type { StreamerCell, StreamerRow } from "../core/api.gen";

/** A week's place in the grid, or this week and the next together. */
export type Order = number | "two";

export type Spot = "DEF" | "K";

/** What a row is worth in `order`; null where there is no number. A bye adds nothing to
 * the two weeks together. */
export function worth(row: StreamerRow, order: Order): number | null {
  if (order !== "two") return row.cells[order]?.points ?? null;
  const two = row.cells.slice(0, 2);
  if (two.some((cell) => !cell.bye && cell.points === null)) return null;
  return two.reduce((sum, cell) => sum + (cell.points ?? 0), 0);
}

/** Best first, rows with no number last; the server's order otherwise (this week's). */
export function sorted(rows: readonly StreamerRow[], order: Order): StreamerRow[] {
  if (order === 0) return [...rows];
  const value = (row: StreamerRow): number => worth(row, order) ?? Number.NEGATIVE_INFINITY;
  return [...rows].sort((a, b) => value(b) - value(a) || 0);
}

/** How dark a cell is, 0 to 4, between the fewest and the most points on the grid. */
export function shadesOf(rows: readonly StreamerRow[]): (points: number | null) => number {
  const all = rows.flatMap((row) => row.cells.flatMap((c) => (c.points === null ? [] : c.points)));
  const low = Math.min(...all);
  const spread = Math.max(...all) - low;
  return (points) =>
    points === null || spread <= 0 ? 0 : Math.round(((points - low) / spread) * 4);
}

/** "vs BUF", "at BUF", "Bye", or nothing where the week's games aren't known. */
export function matchup(cell: StreamerCell): string {
  if (cell.bye) return "Bye";
  if (cell.opponent === null) return "";
  return `${cell.home ? "vs" : "at"} ${cell.opponent}`;
}

export function holderWords(row: StreamerRow): string | null {
  if (row.holder === null) return null;
  if (row.holder === "taken") return row.holderName ?? "Taken";
  return row.holder === "yours" ? "Yours" : "Free";
}

/** Why the first row isn't the one Waivers names, where it isn't. */
export function whyNotFirst(rows: readonly StreamerRow[]): string | null {
  const [first] = rows;
  if (first === undefined || first.holder === null) return null;
  const open = (row: StreamerRow): boolean => row.holder === "free" && !row.started;
  if (open(first)) return null;
  const named = rows.find(open);
  if (named === undefined) return null;
  const why =
    first.holder === "free"
      ? "has already played"
      : first.holder === "yours"
        ? "is already yours"
        : "is taken in your league";
  return `${first.name} is first but ${why}. The best you can still add is ${named.name}.`;
}
