/** The words and small reckoning of the "Weeks ahead" page: what is open in a week, what a
 * usual week scores, and the one sentence that answers "which week leaves me short?". */
import type { AheadWeek, LeagueRulesAnswer } from "../core/api.gen";
import { openingThursday } from "./kickoff";

/** An open kicker or defense spot is normal: people pick one up each week. */
const STREAMED: ReadonlySet<string> = new Set(["K", "DEF"]);

/** A slot as a tag says it: "TE", "FLEX", "SFLX". */
const TAG: Readonly<Record<string, string>> = {
  SUPER_FLEX: "SFLX",
  WRRB_FLEX: "W/R",
  REC_FLEX: "W/T",
  IDP_FLEX: "IDP",
};

const NONE: Readonly<Record<string, string>> = {
  QB: "no quarterback",
  RB: "no running back",
  WR: "no receiver",
  TE: "no tight end",
  K: "no kicker",
  DEF: "no defense",
  FLEX: "nobody for the flex",
  WRRB_FLEX: "nobody for a flex spot",
  REC_FLEX: "nobody for a flex spot",
  SUPER_FLEX: "nobody for the superflex",
  DL: "no defensive lineman",
  LB: "no linebacker",
  DB: "no defensive back",
  IDP_FLEX: "no defender for the flex",
};

/** How many of each slot are open, in the order given. */
function counted(open: readonly string[]): readonly (readonly [string, number])[] {
  const found = new Map<string, number>();
  for (const slot of open) found.set(slot, (found.get(slot) ?? 0) + 1);
  return [...found];
}

/** "TE open", "2 RB open". */
export function openTags(open: readonly string[]): readonly string[] {
  return counted(open).map(
    ([slot, count]) => `${count > 1 ? `${count} ` : ""}${TAG[slot] ?? slot} open`,
  );
}

const joined = (words: readonly string[]): string =>
  words.length < 2 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

const short = (week: AheadWeek): number => week.open.filter((slot) => !STREAMED.has(slot)).length;

const byeCount = (week: AheadWeek, byesKnown: boolean): number =>
  byesKnown ? week.byes.length : 0;

/** How thin a week is, worst first: spots no waiver streamer fills, then everything missing. */
const thinness = (week: AheadWeek, byesKnown: boolean): readonly number[] => [
  short(week),
  byeCount(week, byesKnown) + week.open.length,
];

const compare = (a: AheadWeek, b: AheadWeek, byesKnown: boolean): number => {
  const other = thinness(b, byesKnown);
  const [first = 0, second = 0] = thinness(a, byesKnown).map((n, i) => (other[i] ?? 0) - n);
  return first || second;
};

/** The thinnest week or weeks (equals in what is missing and in points), by week number;
 * none when nobody is on a bye and no spot is open. */
export function thinWeeks(weeks: readonly AheadWeek[], byesKnown: boolean): readonly AheadWeek[] {
  const missing = weeks.filter((week) => (thinness(week, byesKnown)[1] ?? 0) > 0);
  missing.sort((a, b) => compare(a, b, byesKnown) || a.points - b.points || a.week - b.week);
  const worst = missing[0];
  if (worst === undefined) return [];
  return missing.filter(
    (week) =>
      compare(week, worst, byesKnown) === 0 && week.points.toFixed(1) === worst.points.toFixed(1),
  );
}

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];

const spelled = (count: number): string => WORDS[count] ?? String(count);

/** "three on a bye, no defense" */
function missingWords(week: AheadWeek, byesKnown: boolean): string {
  const byes = byeCount(week, byesKnown);
  const spots = counted(week.open).map(([slot, count]) =>
    count > 1 ? `${spelled(count)} ${TAG[slot] ?? slot} spots empty` : (NONE[slot] ?? `no ${slot}`),
  );
  return [...(byes > 0 ? [`${spelled(byes)} on a bye`] : []), ...spots].join(", ");
}

const left = (count: number): string => (count === 1 ? "the week left" : `the ${count} weeks left`);

export function weeksSentence(weeks: readonly AheadWeek[], byesKnown: boolean): string {
  const thin = thinWeeks(weeks, byesKnown);
  const [first] = thin;
  if (first === undefined) {
    return byesKnown
      ? `Nobody is on a bye and no spot is open in ${left(weeks.length)}.`
      : `No open spots in ${left(weeks.length)}.`;
  }
  const what = missingWords(first, byesKnown);
  if (thin.length === 1) {
    const is = weeks.length === 1 ? "the only week left" : "your thinnest";
    return `Week ${first.week} is ${is}: ${what}.`;
  }
  const numbers = joined(thin.map((week) => String(week.week)));
  const alike = thin.every((week) => missingWords(week, byesKnown) === what);
  return alike
    ? `Weeks ${numbers} are your thinnest: ${what} in each.`
    : `Weeks ${numbers} are your thinnest, equally short.`;
}

/** Under this many points below a usual week, nothing is said. */
const WELL_UNDER = 5;

/** The middle value of the weeks shown; `null` with too few to call anything usual. */
export function usualWeek(weeks: readonly AheadWeek[]): number | null {
  if (weeks.length < 3) return null;
  const sorted = weeks.map((week) => week.points).sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  const upper = sorted[mid] ?? 0;
  return sorted.length % 2 === 1 ? upper : ((sorted[mid - 1] ?? 0) + upper) / 2;
}

/** "8 under usual", only for a week well under it. */
export function underUsual(points: number, usual: number | null): string | null {
  if (usual === null || usual - points < WELL_UNDER) return null;
  return `${Math.round(usual - points)} under usual`;
}

const DAY = 86_400_000;

const SHORT_DATE = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

/** The Sunday of an NFL week, "Nov 22": week 1's is three days after the opening Thursday.
 * The season that is on at `now` began this year from March on, else last year. */
export function weekSunday(week: number, now: number): string {
  const at = new Date(now);
  const season = at.getUTCMonth() >= 2 ? at.getUTCFullYear() : at.getUTCFullYear() - 1;
  return SHORT_DATE.format(openingThursday(season) + (3 + (week - 1) * 7) * DAY);
}

/** The first playoff week as the league's rules state it (league_facts.py: Sleeper's
 * "Playoffs start", ESPN's "Playoffs: Weeks 15 to 17"); `null` when they don't. */
export function playoffFrom(rules: LeagueRulesAnswer): number | null {
  for (const row of rules.groups.flatMap((group) => group.rows)) {
    const found =
      row.label === "Playoffs start"
        ? /^Week (\d+)$/.exec(row.value)
        : row.label === "Playoffs"
          ? /^Weeks (\d+) to \d+$/.exec(row.value)
          : null;
    if (found !== null) return Number(found[1]);
  }
  return null;
}
