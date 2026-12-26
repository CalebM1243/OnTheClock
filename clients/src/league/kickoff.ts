/** How far off the next NFL season is. The league opens on the Thursday after Labor Day
 * (the first Monday of September), give or take a day, so the page says "about". */
const DAY = 86_400_000;

/** Noon UTC on the Thursday after Labor Day of `year`. */
function openingThursday(year: number): number {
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
