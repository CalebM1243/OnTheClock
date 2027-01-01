/** How the Stats and Strategies pages write numbers and days. */
export const REPO_URL = "https://github.com/CalebM1243/OnTheClock/blob/main/";

export const signed = (value: number): string =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(Math.round(value))}`;
/** A whole count with thousands separators, the same everywhere on the page. */
export const count = (n: number): string => n.toLocaleString("en-US");
export const pct = (share: number, digits = 0): string => `${(share * 100).toFixed(digits)}%`;
export const seconds = (value: number): string => `${value.toFixed(value < 10 ? 1 : 0)} s`;
/** A difference of two shares in percentage points, e.g. "+11.5 pts". */
export const points = (share: number): string =>
  `${share > 0 ? "+" : share < 0 ? "−" : ""}${Math.abs(share * 100).toFixed(1)} pts`;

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
