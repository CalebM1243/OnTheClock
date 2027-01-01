/** Where each pick falls in a snake or linear draft: the arithmetic the cheat sheet and
 * the Board page share. */

export interface Pick {
  readonly pickNo: number;
  readonly round: number;
  readonly roundPick: number;
}

/** Whether a round runs from spot 1 to the last. A snake turns around every round; a
 * third-round-reversal draft (`reversalRound` 3) repeats the round before it. */
export function runsForward(round: number, linear: boolean, reversalRound = 0): boolean {
  const direction = reversalRound > 0 && round >= reversalRound ? round - 1 : round;
  return linear || direction % 2 === 1;
}

/** The pick of the team in `column` (its first-round spot). */
export function pickOf(round: number, column: number, teams: number, forward: boolean): Pick {
  const roundPick = forward ? column : teams + 1 - column;
  return { pickNo: (round - 1) * teams + roundPick, round, roundPick };
}

/** A spot's own picks, none traded; none when the spot is not one of the draft's. */
export function spotPicks(
  teams: number,
  rounds: number,
  slot: number,
  linear: boolean,
): readonly Pick[] {
  if (slot < 1 || slot > teams) return [];
  return Array.from({ length: Math.max(0, rounds) }, (_, i) =>
    pickOf(i + 1, slot, teams, runsForward(i + 1, linear)),
  );
}
