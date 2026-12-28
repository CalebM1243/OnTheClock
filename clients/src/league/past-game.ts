/** A finished game's two lineups, row by row (Week recap, issue #2044). The answer doesn't
 * say which spot a starter filled, so the rows go by position. */
import type { StoryPlayerLineOut } from "../core/api.gen";

export interface PastRow {
  readonly first: StoryPlayerLineOut | null;
  readonly second: StoryPlayerLineOut | null;
}

/** QB, RB, WR, TE, then anyone else (defenders), then K and DEF. */
const PLACES: Readonly<Record<string, number>> = { QB: 0, RB: 1, WR: 2, TE: 3, K: 5, DEF: 6 };
const OTHER = 4;

const placeOf = (player: StoryPlayerLineOut): number => PLACES[player.position ?? ""] ?? OTHER;

/** One side in order: by position, the higher score first within it. */
const inOrder = (side: readonly StoryPlayerLineOut[]): readonly StoryPlayerLineOut[] =>
  [...side].sort((a, b) => placeOf(a) - placeOf(b) || b.points - a.points);

/** The two sides paired position by position. Where one has more of a position, the other's
 * cell is left blank, so a side with fewer players has fewer of them and nothing made up. */
export function pairUp(
  first: readonly StoryPlayerLineOut[],
  second: readonly StoryPlayerLineOut[],
): readonly PastRow[] {
  const [a, b] = [inOrder(first), inOrder(second)];
  return [0, 1, 2, 3, OTHER, 5, 6].flatMap((place) => {
    const mine = a.filter((p) => placeOf(p) === place);
    const theirs = b.filter((p) => placeOf(p) === place);
    const length = Math.max(mine.length, theirs.length);
    return Array.from({ length }, (_, i) => ({
      first: mine[i] ?? null,
      second: theirs[i] ?? null,
    }));
  });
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
