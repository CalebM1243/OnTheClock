/**
 * What fits the date goes first: the first row whose month (and weekday, when it names
 * any) is today's. Months are 1 to 12, weekdays 0 (Sunday) to 6.
 */
interface Fits {
  readonly months: readonly number[];
  readonly days?: readonly number[];
  readonly hrefs: readonly string[];
}

const tab = (id: string): string => `/app/league/#${id}`;
const SEASON = [9, 10, 11, 12];

export const FITS: readonly Fits[] = [
  { months: SEASON, days: [2], hrefs: [tab("waivers"), tab("week-recap"), tab("trade")] },
  { months: SEASON, days: [3], hrefs: [tab("waivers"), tab("lineup"), tab("trade")] },
  { months: SEASON, days: [4, 5, 6, 0], hrefs: [tab("lineup"), tab("week"), tab("nfl-games")] },
  { months: SEASON, days: [1], hrefs: [tab("week"), tab("nfl-games"), tab("standings")] },
  { months: [1], hrefs: [tab("recap"), tab("draft"), tab("league-history")] },
  { months: [2, 3, 4], hrefs: ["/app/dynasty/", "/app/keepers/", "/app/rewind/"] },
  { months: [5, 6], hrefs: ["/app/strategies/", "/app/keepers/", "/app/stats/"] },
  { months: [7], hrefs: ["/app/board/", "/app/practice/", "/app/scouting/"] },
  { months: [8], hrefs: ["/app/", "/app/cheatsheet/", "/app/practice/"] },
];

export function fitting(now: Date): readonly string[] {
  const month = now.getMonth() + 1;
  const day = now.getDay();
  const found = FITS.find((f) => f.months.includes(month) && (f.days?.includes(day) ?? true));
  return found?.hrefs ?? [];
}
