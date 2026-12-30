/** When the NFL season is on, and how far off the next one is. It opens on the Thursday after
 * Labor Day (the first Monday of September), give or take a day, so the page says "about". */
const DAY = 86_400_000;

/** Noon UTC on the Thursday after Labor Day of `year`. */
export function openingThursday(year: number): number {
  const first = new Date(Date.UTC(year, 8, 1, 12));
  const toMonday = (8 - first.getUTCDay()) % 7;
  return first.getTime() + (toMonday + 3) * DAY;
}

/** The next opening game from `now`. */
export function nextKickoff(now: number): number {
  const year = new Date(now).getUTCFullYear();
  const own = openingThursday(year);
  return now <= own ? own : openingThursday(year + 1);
}

/** No season is on or about to start: from early January (fantasy seasons are over) until a
 * month before the next opening game. */
export function isBetweenSeasons(now: number): boolean {
  const year = new Date(now).getUTCFullYear();
  const soon = now >= openingThursday(year) - 30 * DAY;
  return now > openingThursday(soon ? year : year - 1) + 120 * DAY;
}

/** "About 16 weeks to kickoff"; days once it is under three weeks. */
export function toKickoff(now: number): string {
  const days = Math.max(0, Math.round((nextKickoff(now) - now) / DAY));
  if (days < 2) return "Kickoff is almost here";
  return days < 21
    ? `About ${days} days to kickoff`
    : `About ${Math.round(days / 7)} weeks to kickoff`;
}

/** From March on, the player lists hold this year's numbers (the server's projections
 * turn over then); in January and February they are still last season's. */
export function hasThisYearsPlayers(now: number): boolean {
  return new Date(now).getMonth() >= 2;
}

/** From a season's opening game until fantasy seasons are over. */
export function isSeasonOn(now: number): boolean {
  const year = new Date(now).getUTCFullYear();
  // Before this year's opening game it is last year's season that may still be running.
  const opening = openingThursday(year);
  return !isBetweenSeasons(now) && (now >= opening || now < opening - 30 * DAY);
}

/** What the time of year is about: a fantasy season; the NFL's playoffs after it; the quiet
 * months; the month before kickoff, when leagues draft. Pages' tiles under More name these
 * (`more.when` in a page.json). */
export type TimeOfYear = "season" | "january" | "off" | "august";

export function timeOf(now: number): TimeOfYear {
  if (isSeasonOn(now)) return "season";
  const date = new Date(now);
  // All of August, though its first days are more than a month before kickoff.
  if (!isBetweenSeasons(now) || date.getMonth() === 7) return "august";
  // The Super Bowl is on the second Sunday of February.
  const playoffs = date.getMonth() === 0 || (date.getMonth() === 1 && date.getDate() < 15);
  return playoffs ? "january" : "off";
}

/** The opening game of the season at `now`; in January, the one of the year before. */
export function openedOn(now: number): number {
  const year = new Date(now).getUTCFullYear();
  const own = openingThursday(year);
  return now >= own ? own : openingThursday(year - 1);
}

/** The week of the NFL season at `now`, counted from its opening game. */
export function weekOf(now: number): number {
  return Math.floor((now - openedOn(now)) / (7 * DAY)) + 1;
}
