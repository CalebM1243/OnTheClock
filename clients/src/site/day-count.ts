/** Days on the reader's own calendar. Apart from ready.ts so the League page can count them
 * without the rest of that file. */
const DAY = 86_400_000;

/** The calendar day of `ms` in the reader's time zone, as a day count. */
function dayOf(ms: number, timeZone?: string): number {
  const text = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    ...(timeZone === undefined ? {} : { timeZone }),
  }).format(new Date(ms));
  const [y, m, d] = text.split("-").map(Number);
  return Math.round(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1) / DAY);
}

/** Whole calendar days from `from` to `to` in the reader's time zone (negative: before). */
export function daysBetween(from: number, to: number, timeZone?: string): number {
  return dayOf(to, timeZone) - dayOf(from, timeZone);
}
