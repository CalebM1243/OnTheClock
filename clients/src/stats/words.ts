/** The few words and numbers the Stats page and the Strategies page format the same way.
 * Apart from the page itself, so drawing one does not load the other. */

export const REPO_URL = "https://github.com/CalebM1243/OnTheClock/blob/main/";

export const signed = (value: number): string =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(Math.round(value))}`;

/** A whole count with thousands separators, the same everywhere on the page. */
export const count = (n: number): string => n.toLocaleString("en-US");

/** "14 December 2026" for "2026-12-14". */
export function longDate(iso: string): string {
  const day = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return iso;
  return day.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}
