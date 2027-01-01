/** A finished game's two lineups, row by row (Week recap, issue #2044). The answer doesn't
 * say which spot a starter filled, so the rows go by position; what one position has more of
 * than the other side is paired across positions. */
import type { StoryPlayerLineOut } from "../core/api.gen";

export interface PastRow {
  readonly first: StoryPlayerLineOut | null;
  readonly second: StoryPlayerLineOut | null;
  /** Set on a row that pairs what was left over across positions. */
  readonly flex?: boolean;
}

/** QB, RB, WR, TE, then anyone else (defenders), then K and DEF. */
const PLACES: Readonly<Record<string, number>> = { QB: 0, RB: 1, WR: 2, TE: 3, K: 5, DEF: 6 };
const OTHER = 4;

const placeOf = (player: StoryPlayerLineOut): number => PLACES[player.position ?? ""] ?? OTHER;

/** One side in order: by position, the higher score first within it. */
const inOrder = (side: readonly StoryPlayerLineOut[]): readonly StoryPlayerLineOut[] =>
  [...side].sort((a, b) => placeOf(a) - placeOf(b) || b.points - a.points);

/** Positions whose left-over players may face one another across positions: a flex spot, or a
 * superflex, was filled differently on the two sides. */
const SWAPPABLE: readonly number[] = [0, 1, 2, 3];
/** The left-over rows go after the tight ends. */
const AFTER_TE = 4;

type Sides = readonly [readonly StoryPlayerLineOut[], readonly StoryPlayerLineOut[]];

/** One position of both sides, row by row; a side with fewer of it has blank cells. */
function rowsAt([a, b]: Sides, place: number, length?: number): readonly PastRow[] {
  const mine = a.filter((p) => placeOf(p) === place);
  const theirs = b.filter((p) => placeOf(p) === place);
  return Array.from({ length: length ?? Math.max(mine.length, theirs.length) }, (_, i) => ({
    first: mine[i] ?? null,
    second: theirs[i] ?? null,
  }));
}

/** The two sides paired position by position. Where one has more of a position, the other's
 * cell is left blank, so a side with fewer players has fewer of them and nothing made up. */
export function pairUp(
  first: readonly StoryPlayerLineOut[],
  second: readonly StoryPlayerLineOut[],
): readonly PastRow[] {
  const sides: Sides = [inOrder(first), inOrder(second)];
  return [0, 1, 2, 3, OTHER, 5, 6].flatMap((place) => rowsAt(sides, place));
}

/** The starters: as `pairUp`, except that QBs, RBs, WRs and TEs without a partner at their
 * own position face each other, the higher score first. Only a real difference in number
 * leaves a blank cell. */
export function pairStarters(
  first: readonly StoryPlayerLineOut[],
  second: readonly StoryPlayerLineOut[],
): readonly PastRow[] {
  const sides: Sides = [inOrder(first), inOrder(second)];
  const count = (side: readonly StoryPlayerLineOut[], place: number): number =>
    side.filter((p) => placeOf(p) === place).length;
  const both = SWAPPABLE.flatMap((place) =>
    rowsAt(sides, place, Math.min(count(sides[0], place), count(sides[1], place))),
  );
  const paired = new Set(both.flatMap((row) => [row.first, row.second]));
  const over = (side: readonly StoryPlayerLineOut[]): readonly StoryPlayerLineOut[] =>
    side
      .filter((p) => SWAPPABLE.includes(placeOf(p)) && !paired.has(p))
      .sort((a, b) => b.points - a.points);
  const [a, b] = [over(sides[0]), over(sides[1])];
  const swapped = Array.from({ length: Math.max(a.length, b.length) }, (_, i) => ({
    first: a[i] ?? null,
    second: b[i] ?? null,
    flex: true,
  }));
  const rest = [AFTER_TE, 5, 6].flatMap((place) => rowsAt(sides, place));
  return [...both, ...swapped, ...rest];
}

/** Whether the players' points add up to the side's total, to a hundredth. Where they don't
 * (a league's own correction, a row the answer lacks) no total is shown. */
export function addsUp(side: {
  readonly points: number;
  readonly starters: readonly StoryPlayerLineOut[];
}): boolean {
  const sum = side.starters.reduce((total, player) => total + player.points, 0);
  return Math.abs(sum - side.points) <= 0.01 + 1e-9;
}
