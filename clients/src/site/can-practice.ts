/**
 * Which leagues a practice draft can copy, so a page says so before the tap (#1566):
 * never a dynasty league, and only 8 to 16 teams. What isn't known counts as yes.
 */
type Kind = "redraft" | "keeper" | "dynasty" | "guillotine";

/** What is known of a league's size (its real one, not the pages' 4 to 16) and kind. */
export interface Shape {
  readonly teams?: number | undefined;
  readonly kind?: Kind | undefined;
}

/** The sizes a practice draft takes (the server's model range). */
export const FEWEST = 8;
export const MOST = 16;

export const canPractice = (shape: Shape | undefined): boolean =>
  shape?.kind !== "dynasty" &&
  (shape?.teams === undefined || (shape.teams >= FEWEST && shape.teams <= MOST));

/** The size to offer in place of a league's: its own where that works. */
export const offeredTeams = (teams: number): number =>
  teams > MOST ? MOST : teams < FEWEST ? FEWEST : teams;
