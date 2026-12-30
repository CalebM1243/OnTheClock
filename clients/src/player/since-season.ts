import { bareId } from "../core/player-id";

/** A season is being played from 9 September to 10 January: "Since last season" (#3121)
 * says nothing then, so nothing of it is read. */
export function offSeason(today: Date): boolean {
  const day = (today.getMonth() + 1) * 100 + today.getDate();
  return day >= 111 && day < 909;
}

/** The first two lines of each player's block read on this visit without a league (the
 * Board), for the small card under a mouse there, which asks for nothing of its own. */
const read = new Map<string, readonly string[]>();

export function keepSince(playerId: string, lines: readonly string[]): void {
  read.set(bareId(playerId), lines.slice(0, 2));
}

export function heldSince(playerId: string): readonly string[] {
  return read.get(bareId(playerId)) ?? [];
}
