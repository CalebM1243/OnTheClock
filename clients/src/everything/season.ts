/**
 * What fits the date goes first. While games are played it goes by the weekday, and by
 * whether fantasy playoffs are on; after that by the time of year, then the month. A season
 * runs from its opening game until fantasy leagues are over (league/kickoff.ts), not from the
 * first of a month: early September is the busiest draft week, and a title game can be played
 * in January.
 */
import { isSeasonOn, timeOf, weekOf } from "../league/kickoff";

const tab = (id: string): string => `/app/league/#${id}`;
/** The daily puzzle: under Good for today in the months without games. */
const PUZZLE = "/app/who-is-it/";
/** A whole season to play while there is none. */
const PAST_YEAR = "/app/past-year/";

/** By weekday, 0 (Sunday) to 6. */
const GAMES = [tab("lineup"), tab("week"), tab("nfl-games")];
const IN_SEASON: readonly (readonly string[])[] = [
  GAMES,
  [tab("week"), tab("nfl-games"), tab("standings")],
  [tab("waivers"), tab("week-recap"), tab("trade")],
  [tab("waivers"), tab("lineup"), tab("trade")],
  GAMES,
  GAMES,
  GAMES,
];
/** The week fantasy playoffs start: offers are over, the bracket is what matters. */
const PLAYOFF_WEEK = 15;

const NFL_PLAYOFFS = [
  "/app/nfl-playoffs/",
  "/app/playoff-pool/",
  tab("recap"),
  tab("draft"),
  PUZZLE,
];
const DRAFT_SOON = [
  "/app/",
  "/app/board/",
  "/app/this-or-that/",
  "/app/practice/",
  "/app/cheatsheet/",
  "/app/scoring/",
];
/** The quiet months, 1 to 12. */
const QUIET: Readonly<Record<number, readonly string[]>> = {
  2: ["/app/dynasty/", "/app/keepers/", "/app/rewind/", PAST_YEAR, PUZZLE],
  3: ["/app/dynasty/", "/app/keepers/", "/app/rewind/", PAST_YEAR, PUZZLE],
  4: ["/app/dynasty/", "/app/keepers/", "/app/rewind/", PAST_YEAR, PUZZLE],
  5: ["/app/board/", "/app/this-or-that/", "/app/strategies/", PAST_YEAR, PUZZLE],
  6: ["/app/board/", "/app/this-or-that/", "/app/strategies/", PAST_YEAR, PUZZLE],
  7: ["/app/board/", "/app/practice/", "/app/scouting/", PAST_YEAR, PUZZLE],
};

/** Every address above, for the test that each is a page. */
export const FITS: readonly string[] = [
  ...IN_SEASON.flat(),
  tab("odds"),
  ...NFL_PLAYOFFS,
  ...DRAFT_SOON,
  ...Object.values(QUIET).flat(),
];

export function fitting(now: Date): readonly string[] {
  const at = now.getTime();
  if (isSeasonOn(at)) {
    const picks = IN_SEASON[now.getDay()] ?? GAMES;
    if (weekOf(at) < PLAYOFF_WEEK) return picks;
    return [...picks.filter((href) => href !== tab("trade")), tab("odds")];
  }
  if (timeOf(at) === "january") return NFL_PLAYOFFS;
  return QUIET[now.getMonth() + 1] ?? DRAFT_SOON;
}

/** The page's groups in the order for today: the draft's first from May until the opening
 * game, the season's looks back first between a season's end and May, else as listed. */
export function groupsFor<G extends string>(
  now: Date,
  groups: readonly G[],
  draft: G,
  after: G,
): G[] {
  if (isSeasonOn(now.getTime())) return [...groups];
  const first = now.getMonth() < 4 ? after : draft;
  return [first, ...groups.filter((group) => group !== first)];
}
