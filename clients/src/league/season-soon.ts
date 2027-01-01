/**
 * The More list's share of the season's dates (issue #2983), apart from season-dates.ts so
 * the League pages' first load stays small. Pure.
 */
import type { DateRow } from "../core/api.gen";

const DAY_MS = 86_400_000;
/** A week's last game is over this long after its kickoff. */
const GAME_MS = 4 * 3600 * 1000;

/** The moment a row stands on: its own, else its week's last kickoff. */
export function stands(row: DateRow): number | null {
  const iso = row.at ?? row.weekEnds;
  const ms = iso === null ? Number.NaN : Date.parse(iso);
  return Number.isNaN(ms) ? null : ms;
}

/** Whole days of the reader's calendar from `now` to `ms`. */
export function daysTo(ms: number, now: number): number {
  const start = (at: number): number => new Date(at).setHours(0, 0, 0, 0);
  return Math.round((start(ms) - start(now)) / DAY_MS);
}

export function isPast(row: DateRow, now: number): boolean {
  const ms = stands(row);
  return ms !== null && ms + (row.at === null ? GAME_MS : 0) < now;
}

/** Within the week before it: days left, else `null`. */
function thisWeek(row: DateRow | undefined, now: number): number | null {
  const ms = row === undefined ? null : stands(row);
  if (row === undefined || ms === null || isPast(row, now)) return null;
  const days = daysTo(ms, now);
  return days > 7 ? null : days;
}

/** The More row's line: "Trade deadline Tuesday", or that the playoffs are next week. */
export function soonLine(rows: readonly DateRow[], now: number): string | null {
  const deadline = rows.find((row) => row.key === "deadline");
  const days = thisWeek(deadline, now);
  if (deadline !== undefined && days !== null) {
    const weekday = new Date(stands(deadline) ?? now).toLocaleDateString("en-US", {
      weekday: "long",
    });
    const when = days <= 0 ? "today" : days === 1 ? "tomorrow" : weekday;
    return `Trade deadline ${when}`;
  }
  const playoffs = rows.some((row) => row.key === "final");
  const end = rows.find((row) => row.key === "regular_end");
  return playoffs && thisWeek(end, now) !== null ? "Playoffs start next week" : null;
}
