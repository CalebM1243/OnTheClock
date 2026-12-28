/** The words of a practice report's days, for the report's page, "Who is hurt" and the
 * player view (issues #2197, #2576). */
import type { PracticeDay, PracticeLine } from "./api.gen";

export type Mark = PracticeDay["mark"];

/** The sign beside each word; the word carries the meaning, never the sign or a color. */
export const MARKS: Readonly<Record<Mark, readonly [sign: string, word: string]>> = {
  full: ["●", "Full"],
  limited: ["◐", "Limited"],
  none: ["○", "No practice"],
  resting: ["–", "Resting"],
  unknown: ["?", "Not known"],
  later: ["·", "Not in yet"],
};

/** The shortest words, for a line that names several days. */
const SHORT: Readonly<Record<Mark, string>> = {
  full: "full",
  limited: "limited",
  none: "no",
  resting: "resting",
  unknown: "not known",
  later: "not in yet",
};

/** "Wed", from "2026-12-30". */
export function dayWord(day: string): string {
  const at = Date.parse(`${day}T12:00:00Z`);
  if (Number.isNaN(at)) return "";
  return new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone: "UTC" }).format(at);
}

/** The days there is something to say of: those still to come are left off. */
export const daysIn = (line: PracticeLine | undefined): readonly PracticeDay[] =>
  line === undefined ? [] : line.days.filter((day) => day.mark !== "later");

/** "Wed no, Thu limited"; "" with nothing to say. */
export const shortDays = (line: PracticeLine | undefined): string =>
  daysIn(line)
    .map(({ day, mark }) => `${dayWord(day)} ${SHORT[mark]}`)
    .join(", ");

export const CREDIT = "Practice days from nflverse's injury reports (CC BY 4.0).";
