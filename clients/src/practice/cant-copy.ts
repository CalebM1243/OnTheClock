/**
 * A league no practice draft can copy (#1566): what to say in place of an error, and the
 * size of the draft offered from the settings instead.
 */

/** The sizes a practice draft takes (the server's model range). */
const FEWEST = 8;
const MOST = 16;

export interface CantCopy {
  readonly words: string;
  /** The offered draft's size. */
  readonly teams: number;
}

/** `refused`: why the league's teams could not be read. `teams`: how many are listed (0:
 * no list). */
export function cantCopy(refused: string | null, teams: number): CantCopy | null {
  // The server's words for a dynasty league (`practice/league.py`); compared, not reworded.
  if (refused?.startsWith("dynasty")) {
    return { words: "Practice can't copy a dynasty league yet.", teams: 12 };
  }
  if (teams === 0 || (teams >= FEWEST && teams <= MOST)) return null;
  return {
    words: `Practice takes 8 to 16 teams. Yours has ${teams}.`,
    teams: teams > MOST ? MOST : FEWEST,
  };
}
