/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { h } from "preact";

import type { IconName } from "../site/Icon";
import { LIST } from "../site/league-list-rows";
import type { ListRow } from "../site/league-row-lists.mjs";
import { lineupTab, tradeTab, waiversTab } from "./later-tabs";
import { meta, type MoreId } from "./more-meta";
import { MorePage } from "./more-loader";
import { SOME_MOVES, type NoMoves, type Play } from "./play";
import { thisWeekTab } from "./ThisWeek";
import type { LeagueTab } from "./types";

/** A page under More: its code is loaded when it is first opened (more-pages.ts). */
function more(page: MoreId): { readonly page: MoreId; readonly tab: LeagueTab } {
  return { page, tab: { ...meta(page), panel: (props) => h(MorePage, { ...props, page }) } };
}

/** The buttons that stay on screen. */
export const MAIN_TABS: readonly LeagueTab[] = [thisWeekTab, lineupTab, waiversTab, tradeTab];

/** The pages under "More", in two groups, each with the question it answers. */
export interface MoreGroup {
  readonly title: string;
  readonly items: readonly {
    readonly page: MoreId;
    readonly tab: LeagueTab;
    readonly about: string;
    readonly icon: IconName;
    /** The platforms whose list has the row: Yahoo has nothing for some pages to read, and
     * only Sleeper sends other teams' claims. */
    readonly on: ListRow[4];
  }[];
}

/** A row of the More list, from the page's own file (pages/<page>.json). */
function row(page: MoreId): MoreGroup["items"][number] {
  const [, , about, icon, on = "all"] = LIST.find(([key]) => key === page) ?? [];
  return { ...more(page), about: about ?? "", icon: icon as IconName, on };
}

/** The groups of the list, by the name a page's file gives. */
const GROUPS = [
  ["now", "This week"],
  ["race", "The race"],
  ["back", "Looking back"],
] as const;

export const MORE_GROUPS: readonly MoreGroup[] = GROUPS.map(([slot, title]) => ({
  title,
  items: LIST.filter(([, group]) => group === slot).map(([page]) => row(page)),
}));

/** A guillotine league's whole race: one row in place of the pages about games. */
const WHOS_LEFT = row("who");

const withoutRegret = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: group.items.filter((item) => item.tab.id !== "regret"),
});

const BEST_BALL_MANAGERS = "Each manager's trades and pickups.";

/** The rows of a best ball league: nobody sets a lineup, so none is judged. */
const withoutLineups = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: withoutRegret(group).items.map((item) =>
    item.tab.id === "managers" ? { ...item, about: BEST_BALL_MANAGERS } : item,
  ),
});

/** The rows under More for this league. `play` is `null` while its kind isn't known: then no
 * row that may have to go is shown. In best ball no one leaves points on the bench. */
export function moreGroups(play: Play | null): readonly MoreGroup[] {
  if (play === "usual") return MORE_GROUPS;
  if (play === "best" || play === "settled") return MORE_GROUPS.map(withoutLineups);
  const guillotine = play === "guillotine";
  const weeks = MORE_GROUPS.flatMap((group) => group.items).filter((item) => item.page === "weeks");
  return MORE_GROUPS.map((group) => ({
    title: group.title,
    items:
      group.title === "The race"
        ? guillotine
          ? [WHOS_LEFT, ...weeks, ...group.items.filter((item) => item.page === "rules")]
          : []
        : (guillotine ? group : withoutRegret(group)).items.filter(
            (item) => item.tab.needsOpponents !== true,
          ),
  })).filter((group) => group.items.length > 0);
}

/** A dynasty league's own first row, under its own heading: the tabs count this season only (issue #1567). */
const DYNASTY_ROSTER = row("roster");

type Row = MoreGroup["items"][number];

/** A row as it reads in a league whose season can hold no trade, no pickup or neither;
 * `null`: the page could never hold anything, so the row goes (issue #1743). The tab ids
 * stay in {@link TABS}, so an old link still opens the page. */
function withoutMoves(item: Row, no: NoMoves): Row | null {
  const neither = no.trades && no.pickups;
  switch (item.page) {
    case "whatif":
      return no.trades ? null : item;
    case "moves":
      if (neither) return null;
      if (no.trades) return { ...item, about: "Every pickup, graded." };
      return no.pickups ? { ...item, about: "Every trade, graded." } : item;
    case "managers":
      if (!neither) return item;
      // Best ball's row is about trades and pickups only: with neither it says nothing.
      return item.about === BEST_BALL_MANAGERS
        ? null
        : { ...item, about: "Each manager's lineup skill." };
    case "recap":
      if (neither) return { ...item, about: "Awards: champion, luckiest team, draft steal." };
      if (no.trades) return { ...item, about: "Awards: best pickup, most active manager." };
      return no.pickups ? { ...item, about: "Awards: best trade, most active manager." } : item;
    default:
      return item;
  }
}

/** {@link moreGroups} with a dynasty league's roster first: the pages under it count one
 * season, and it keeps its players for years. `no`: what the league's season can never
 * hold; a page about nothing else is left out. */
export function moreRows(
  play: Play | null,
  dynasty: boolean,
  no: NoMoves = SOME_MOVES,
): readonly MoreGroup[] {
  const all = moreGroups(play);
  const kept =
    no.trades || no.pickups
      ? all
          .map((group) => ({
            ...group,
            items: group.items.flatMap((item) => withoutMoves(item, no) ?? []),
          }))
          .filter((group) => group.items.length > 0)
      : all;
  // Nothing is added while the league's kind isn't known: the rows would jump.
  if (!dynasty || play === null) return kept;
  return [{ title: "Your players", items: [DYNASTY_ROSTER] }, ...kept];
}

/** Every tab: the buttons first, then what is under More. Ids never change, so alert
 * links keep working. */
export const TABS: readonly LeagueTab[] = [
  ...MAIN_TABS,
  ...MORE_GROUPS.flatMap((group) => group.items.map((item) => item.tab)),
  // The pages with no place of their own in the list: a guillotine or dynasty league's own
  // row, and those opened from elsewhere.
  ...LIST.filter(([, group]) => group === null).map(([page]) => row(page).tab),
];

/** The page a fresh visit opens on. */
export const FIRST_TAB: LeagueTab = thisWeekTab;

/** Pages opened from one of the four tabs, by the tab each goes back to. */
export const UNDER: Readonly<Partial<Record<string, string>>> = { [meta("players").id]: "waivers" };

/** True for a page that is opened from the More list, or lies past it in the row. */
export function isMoreTab(id: string): boolean {
  return !MAIN_TABS.some((tab) => tab.id === id);
}

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
