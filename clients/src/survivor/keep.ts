/** Your entries, kept on this device only. */
import type { TextStore } from "../dashboard/remembered";
import type { Picks } from "./plan";

export const SURVIVOR_KEY = "ontheclock.survivor.v1";
export const MAX_ENTRIES = 10;

const entryOf = (value: unknown): Picks => {
  const picks = new Map<number, string>();
  if (typeof value !== "object" || value === null) return picks;
  for (const [week, team] of Object.entries(value)) {
    const n = Number(week);
    if (Number.isInteger(n) && n >= 1 && n <= 18 && typeof team === "string") picks.set(n, team);
  }
  return picks;
};

/** The entries kept for `season`; one empty entry when there are none. */
export function loadEntries(storage: TextStore, season: number): Picks[] {
  try {
    const raw = JSON.parse(storage.getItem(SURVIVOR_KEY) ?? "null") as {
      season?: unknown;
      entries?: unknown;
    } | null;
    if (raw?.season === season && Array.isArray(raw.entries) && raw.entries.length > 0) {
      return raw.entries.slice(0, MAX_ENTRIES).map(entryOf);
    }
  } catch {
    // Blocked or damaged storage: start fresh.
  }
  return [new Map()];
}

export function saveEntries(storage: TextStore, season: number, entries: readonly Picks[]): void {
  try {
    const kept = entries.map((picks) => Object.fromEntries(picks));
    storage.setItem(SURVIVOR_KEY, JSON.stringify({ season, entries: kept }));
  } catch {
    // Full or blocked storage: it holds for this visit.
  }
}

/** The club put in `week` (tapped again: taken out). A club is used once: it leaves the
 * week it was in. */
export function toggle(picks: Picks, week: number, team: string): Picks {
  const next = new Map([...picks].filter(([w, t]) => w !== week && t !== team));
  if (picks.get(week) !== team) next.set(week, team);
  return next;
}
