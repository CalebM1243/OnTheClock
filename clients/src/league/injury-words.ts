/** The words of the Injury luck page. They say what happened; they forecast and advise
 * nothing. */
import { plural } from "./plural";

export function ordinal(n: number): string {
  const tail = n % 100;
  if (tail >= 11 && tail <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
}

/** "week 3", "weeks 3, 5 and 6", "weeks 1 to 14". */
export function weeksWords(weeks: readonly number[]): string {
  if (weeks.length === 1) return `week ${weeks[0]}`;
  const run = weeks.every((week, i) => i === 0 || week === (weeks[i - 1] ?? 0) + 1);
  if (run && weeks.length > 3) return `weeks ${weeks[0]} to ${weeks.at(-1)}`;
  return `weeks ${weeks.slice(0, -1).join(", ")} and ${weeks.at(-1)}`;
}

/** "the most of 12", "2nd most of 12"; level teams share a place. */
export function placeWords(place: number, teams: number): string {
  return `${place === 1 ? "the" : ordinal(place)} most of ${teams}`;
}

export function aboutPoints(points: number): string {
  return `about ${plural(Math.round(points), "point")}`;
}
