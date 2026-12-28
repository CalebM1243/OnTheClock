/** The page's sentences. A change in a list isn't a news item, so each says what Sleeper
 * lists and since when we saw it. */
import type { ClubChangeOut } from "./load";

export const dayWords = (day: string): string =>
  new Date(`${day}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });

export function moveWords(change: ClubChangeOut): string {
  const { before, after } = change;
  if (after === null) return `No club. Was with ${before ?? "a club"}.`;
  return before === null ? `Now with ${after}.` : `Now with ${after}, was with ${before}.`;
}

const percent = (share: number): number => Math.round(share * 100);

/** "62% of targets and 4% of carries", leaving out what rounds to nothing; "" for neither. */
export function shareWords(targets: number, carries: number): string {
  return [
    percent(targets) > 0 ? `${percent(targets)}% of targets` : "",
    percent(carries) > 0 ? `${percent(carries)}% of carries` : "",
  ]
    .filter((part) => part !== "")
    .join(" and ");
}

export function numberWords(change: ClubChangeOut, season: number | null): string {
  if (change.points === null || season === null) return "";
  const place = change.place === null ? "" : `, ${change.position}${change.place}`;
  const scored = `${change.points.toFixed(1)} points in ${season}${place}.`;
  const left = shareWords(change.targetShare ?? 0, change.carryShare ?? 0);
  return left === "" ? scored : `${scored} He had ${left} there.`;
}

/** What a club's departures had between them, "" when nothing is known. */
export function openWords(club: string, changes: readonly ClubChangeOut[]): string {
  const gone = changes.filter((c) => c.before === club);
  const sum = (pick: (c: ClubChangeOut) => number | null): number =>
    gone.reduce((total, c) => total + (pick(c) ?? 0), 0);
  const left = shareWords(
    sum((c) => c.targetShare),
    sum((c) => c.carryShare),
  );
  return left === "" ? "" : `The players gone from ${club} had ${left}.`;
}
