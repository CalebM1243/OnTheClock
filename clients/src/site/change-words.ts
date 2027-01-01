/** A change to a player in plain words, for the pages that list them. Only what the lists
 * say: no cause and no return date. */
import { clubOf } from "../teams/clubs";

export interface Change {
  readonly kind: "injury" | "club" | "depth" | "snaps" | "adds";
  readonly before: string | null;
  readonly after: string | null;
}

const club = (code: string): string => `the ${clubOf(code)?.name ?? code}`;

function injuryWords({ before, after }: Change): string {
  if (after === null) return `No longer listed as ${before ?? "hurt"}.`;
  return before === null ? `Now listed as ${after}.` : `Now ${after}, was ${before}.`;
}

function clubWords({ before, after }: Change): string {
  if (after === null) {
    return before === null ? "Without a club." : `Without a club, was with ${club(before)}.`;
  }
  return before === null
    ? `Signed by ${club(after)}.`
    : `Now with ${club(after)}, was with ${club(before)}.`;
}

const PLACES: Readonly<Record<string, string>> = { 1: "1st", 2: "2nd", 3: "3rd" };

const place = (at: string): string => PLACES[at] ?? `${at}th`;

/** `position`: what he plays, as "WR". The chart is its club's first four at each. */
function depthWords({ before, after }: Change, position: string): string {
  if (after === null) return `Off the depth chart, was ${place(before ?? "")} ${position}.`;
  return before === null
    ? `Now ${place(after)} ${position} on the depth chart.`
    : `Now ${place(after)} ${position} on the depth chart, was ${place(before)}.`;
}

export function changeWords(change: Change, position = ""): string {
  if (change.kind === "injury") return injuryWords(change);
  if (change.kind === "club") return clubWords(change);
  if (change.kind === "depth") return depthWords(change, position);
  if (change.kind === "snaps") {
    return `Played ${change.after}% of the snaps in his last two games, ${change.before}% before.`;
  }
  return change.after === "1" ? "The most added player today." : "One of the most added today.";
}
