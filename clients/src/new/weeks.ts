/** How What's new is laid out: this week's best three, the rest of the week by group, and
 * each earlier week for folding away. */
import { daysAgo, GROUPS, groupOf, type Group, type WhatsNew } from "../site/whats-new-list";

export const BEST = 3;
const WEEK = 7;

export interface Grouped {
  readonly group: Group;
  readonly entries: readonly WhatsNew[];
}

export interface Earlier {
  /** "Dec 15 to Dec 21". */
  readonly name: string;
  readonly groups: readonly Grouped[];
}

export interface Weeks {
  readonly best: readonly WhatsNew[];
  readonly rest: readonly Grouped[];
  readonly earlier: readonly Earlier[];
}

function grouped(entries: readonly WhatsNew[]): Grouped[] {
  return GROUPS.map((group) => ({
    group,
    entries: entries.filter((entry) => groupOf(entry) === group),
  })).filter((found) => found.entries.length > 0);
}

/** The first and last day of the week that ended `back` weeks before now. */
function weekName(now: Date, back: number): string {
  const day = (ago: number): string =>
    new Date(now.getFullYear(), now.getMonth(), now.getDate() - ago).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
    });
  return `${day(back * WEEK + WEEK - 1)} to ${day(back * WEEK)}`;
}

/** `entries` come newest first and stay so inside each list. */
export function weeksOf(entries: readonly WhatsNew[], now: Date): Weeks {
  const weeks = new Map<number, WhatsNew[]>();
  for (const entry of entries) {
    const back = Math.floor(daysAgo(entry, now) / WEEK);
    weeks.set(back, [...(weeks.get(back) ?? []), entry]);
  }
  const latest = weeks.get(0) ?? [];
  const best = latest.filter((entry) => entry.big === true).slice(0, BEST);
  return {
    best,
    rest: grouped(latest.filter((entry) => !best.includes(entry))),
    earlier: [...weeks]
      .filter(([back]) => back > 0)
      .sort(([a], [b]) => a - b)
      .map(([back, list]) => ({ name: weekName(now, back), groups: grouped(list) })),
  };
}
