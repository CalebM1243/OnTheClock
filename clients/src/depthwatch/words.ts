/** The page's sentences: what Sleeper's list shows, and the day we first saw it. */
import type { DepthChangeOut } from "./load";

export const dayWords = (day: string): string =>
  new Date(`${day}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });

export function ordinal(place: number): string {
  const teens = place % 100 >= 11 && place % 100 <= 13;
  const ending = teens ? "th" : (["th", "st", "nd", "rd"][place % 10] ?? "th");
  return `${place}${ending}`;
}

export type Way = "up" | "down" | null;

/** `null` for a man at a new club: that is no promotion or demotion. */
export function wayOf(change: DepthChangeOut): Way {
  const { before, after, wasClub } = change;
  if (wasClub !== null) return null;
  if (after === null) return "down";
  if (before === null) return "up";
  if (before === after) return null;
  return after < before ? "up" : "down";
}

export function placeWords(change: DepthChangeOut): string {
  const { before, after, position, club, wasClub } = change;
  if (wasClub !== null) {
    const now = after === null ? "off the chart" : `${ordinal(after)} ${position} at ${club}`;
    return `New club: ${now}, was with ${wasClub}.`;
  }
  if (after === null) {
    return before === null ? "Off the chart." : `Off the ${club} chart, was ${ordinal(before)}.`;
  }
  if (before === null) return `New on the ${club} chart, ${ordinal(after)}.`;
  return `${ordinal(before)} to ${ordinal(after)}`;
}
