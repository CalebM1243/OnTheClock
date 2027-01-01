/** Sleeper's owned and started numbers in words, for a free player's row and the player
 * view. Shown only: they are Sleeper leagues' numbers, never who has him in this league. */

/** "62%", and "Under 1%" for a share that rounds to nothing. */
export const percent = (share: number): string => (share < 1 ? "Under 1%" : `${share}%`);

/** A change of this many points or more since the week before is worth a line. */
const MOVED = 5;

/** The lines under the owned figure: how often he is started, and a change worth naming. */
export function ownedNotes(started?: number, change?: number): string[] {
  const lines: string[] = [];
  if (started !== undefined) lines.push(`Started in ${percent(started).toLowerCase()}`);
  if (change !== undefined && Math.abs(change) >= MOVED) {
    lines.push(`${change > 0 ? "Up" : "Down"} ${Math.abs(change)} since last week`);
  }
  return lines;
}
