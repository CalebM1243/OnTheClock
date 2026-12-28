/** Who is marked taken in the person's pool: kept on this device, one list a season. */
import type { TextStore } from "../dashboard/remembered";

export const takenKey = (season: number): string => `ontheclock.playoffpool.${season}`;

export function readTaken(store: TextStore, season: number): ReadonlySet<string> {
  try {
    const read: unknown = JSON.parse(store.getItem(takenKey(season)) ?? "[]");
    return new Set(Array.isArray(read) ? read.filter((id) => typeof id === "string") : []);
  } catch {
    return new Set();
  }
}

export function writeTaken(store: TextStore, season: number, taken: ReadonlySet<string>): void {
  try {
    store.setItem(takenKey(season), JSON.stringify([...taken]));
  } catch {
    // Full or blocked storage: the marks last as long as the page does.
  }
}
