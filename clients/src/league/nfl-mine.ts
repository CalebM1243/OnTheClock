/** Whose players are in which NFL game: mine and my opponent's from this week's matchup,
 * or only mine where there is no matchup (an off week, a guillotine league). */
import type { LineupOut, LineupPlayerOut, MatchupOut } from "../core/api.gen";

export interface Sides {
  /** My starters. */
  readonly mine: readonly LineupPlayerOut[];
  readonly bench: readonly LineupPlayerOut[];
  /** The opponent's starters; none without a matchup. */
  readonly theirs: readonly LineupPlayerOut[];
}

export const NOBODY: Sides = { mine: [], bench: [], theirs: [] };

const found = (players: readonly (LineupPlayerOut | null)[]): readonly LineupPlayerOut[] =>
  players.filter((player): player is LineupPlayerOut => player !== null);

export function sidesOf(both: MatchupOut | null, lineup: LineupOut | null): Sides {
  if (both !== null) {
    return {
      mine: found(both.seats.map((seat) => seat.mine)),
      bench: both.mine.bench,
      theirs: found(both.seats.map((seat) => seat.theirs)),
    };
  }
  const seats = lineup?.setSeats ?? lineup?.best ?? [];
  return { ...NOBODY, mine: found(seats.map((seat) => seat.player)) };
}

/** Those of each side whose club is `away` or `home`. */
export function inGame(sides: Sides, away: string, home: string): Sides {
  const here = (players: readonly LineupPlayerOut[]): readonly LineupPlayerOut[] =>
    players.filter((player) => player.team === away || player.team === home);
  return { mine: here(sides.mine), bench: here(sides.bench), theirs: here(sides.theirs) };
}
