/** A change to a player in plain words, for the pages that list them. Only what the lists
 * say: no cause and no return date. */
import { clubOf } from "../teams/clubs";

export interface Change {
  readonly kind: "injury" | "club" | "snaps" | "adds";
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

export function changeWords(change: Change): string {
  if (change.kind === "injury") return injuryWords(change);
  if (change.kind === "club") return clubWords(change);
  if (change.kind === "snaps") {
    return `Played ${change.after}% of the snaps in his last two games, ${change.before}% before.`;
  }
  return change.after === "1" ? "The most added player today." : "One of the most added today.";
}
