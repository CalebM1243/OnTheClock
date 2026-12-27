/** The words of the "Weeks ahead" page: what is open in a week, and the one sentence that
 * answers "which week leaves me short?". */
import type { AheadWeek } from "../core/api.gen";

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

const short = (week: AheadWeek): readonly string[] =>
  week.open.filter((slot) => !STREAMED.has(slot));

/** The week with most spots open (kickers and defenses aside), the fewest points between
 * equals; `null` when none has one. */
export function thinWeek(weeks: readonly AheadWeek[]): AheadWeek | null {
  const thin = weeks.filter((week) => short(week).length > 0);
  thin.sort((a, b) => short(b).length - short(a).length || a.points - b.points || a.week - b.week);
  return thin[0] ?? null;
}

const left = (count: number): string => (count === 1 ? "the week left" : `the ${count} weeks left`);

function thinSentence(week: AheadWeek, byesKnown: boolean): string {
  const what = counted(short(week)).map(([slot, count]) =>
    count > 1 ? `${count} ${TAG[slot] ?? slot} spots empty` : (NONE[slot] ?? `no ${slot}`),
  );
  const count = byesKnown ? week.byes.length : 0;
  const byes = count === 0 ? "" : `, and ${count} ${count === 1 ? "player" : "players"} on a bye`;
  return `Week ${week.week} is your thin week: ${joined(what)}${byes}.`;
}

export function weeksSentence(weeks: readonly AheadWeek[], byesKnown: boolean): string {
  const thin = thinWeek(weeks);
  if (thin !== null) return thinSentence(thin, byesKnown);
  return weeks.some((week) => week.open.length > 0)
    ? `Only a kicker or defense spot opens up in ${left(weeks.length)}.`
    : `No open spots in ${left(weeks.length)}.`;
}
