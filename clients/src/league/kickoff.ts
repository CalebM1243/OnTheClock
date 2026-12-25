/** When the NFL season is on. It opens on the Thursday after Labor Day (the first Monday of
 * September), give or take a day. */
const DAY = 86_400_000;

/** Noon UTC on the Thursday after Labor Day of `year`. */
export function openingThursday(year: number): number {
  const first = new Date(Date.UTC(year, 8, 1, 12));
  const toMonday = (8 - first.getUTCDay()) % 7;
  return first.getTime() + (toMonday + 3) * DAY;
}

/** No season is on or about to start: from early January (fantasy seasons are over) until a
 * month before the next opening game. */
export function isBetweenSeasons(now: number): boolean {
  const year = new Date(now).getUTCFullYear();
  const soon = now >= openingThursday(year) - 30 * DAY;
  return now > openingThursday(soon ? year : year - 1) + 120 * DAY;
}

/** From a season's opening game until fantasy seasons are over. */
export function isSeasonOn(now: number): boolean {
  const year = new Date(now).getUTCFullYear();
  // Before this year's opening game it is last year's season that may still be running.
  const opening = openingThursday(year);
  return !isBetweenSeasons(now) && (now >= opening || now < opening - 30 * DAY);
}
