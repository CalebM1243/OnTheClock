/**
 * How many of each position the room is expected to take before the person picks again:
 * the who-lasts chances added up. A draft room shows who is left; this says how fast each
 * position is about to empty, which is what "can I wait on a quarterback?" turns on.
 *
 * Only shown: nothing here changes the advice, a value or an order.
 */
import type { OddsRow, OddsView } from "./view";

export interface GoingPosition {
  readonly position: string;
  /** Whole players, at least 1. */
  readonly count: number;
}

export interface Going {
  /** The pick the count runs to ("3.07"), or null when the board doesn't name it. */
  readonly by: string | null;
  /** Most first; ties in the order the table lists the positions. */
  readonly positions: readonly GoingPosition[];
}

/** The chance the count is made from: to the next pick, or on the person's own turn (when
 * everyone is still there at this pick) to the one after. */
function lasts(row: OddsRow, showNext: boolean): number | null {
  const chance = showNext ? row.next : row.following;
  return chance === null || !Number.isFinite(chance) ? null : Math.min(1, Math.max(0, chance));
}

/** Whole players that add up to the whole total: each position gets its whole part, and
 * what is left over goes to the positions nearest to losing one more. Rounding each alone
 * would turn 1.4 + 1.3 + 0.7 + 0.6 (four picks) into two players. */
function shares(expected: readonly (readonly [string, number])[]): GoingPosition[] {
  const total = Math.round(expected.reduce((sum, [, gone]) => sum + gone, 0));
  const out = expected.map(([position, gone]) => ({ position, count: Math.floor(gone), gone }));
  let left = total - out.reduce((sum, one) => sum + one.count, 0);
  const nearest = [...out].sort((a, b) => (b.gone % 1) - (a.gone % 1));
  for (const one of nearest) {
    if (left <= 0) break;
    one.count += 1;
    left -= 1;
  }
  return out.map(({ position, count }) => ({ position, count }));
}

/** Null when the table isn't ready, has no chances to add up, or nobody is expected to go
 * (the person picks again right away). A position left with no whole player is not named. */
export function goingBy(odds: OddsView): Going | null {
  if (odds.status !== "ready") return null;
  const expected = new Map<string, number>();
  for (const row of odds.rows) {
    const chance = lasts(row, odds.showNext);
    if (chance === null || row.position === null) continue;
    expected.set(row.position, (expected.get(row.position) ?? 0) + (1 - chance));
  }
  const positions = shares([...expected])
    .filter((one) => one.count >= 1)
    // A stable sort: ties stay in the table's order.
    .sort((a, b) => b.count - a.count);
  if (positions.length === 0) return null;
  return { by: odds.showNext ? odds.nextLabel : odds.followingLabel, positions };
}

/** "Likely gone by 3.07" / "Likely gone by your next pick". */
export function goingHead(going: Going): string {
  return `Likely gone by ${going.by ?? "your next pick"}`;
}

/** The whole line, as it is read out: "Likely gone by 3.07: 4 RB, 3 WR, 1 QB". */
export function goingWords(going: Going): string {
  const parts = going.positions.map((one) => `${one.count} ${one.position}`);
  return `${goingHead(going)}: ${parts.join(", ")}`;
}
