/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { h } from "preact";

import type { IconName } from "../site/Icon";
import { lineupTab } from "./Lineup";
import { MORE, type MoreId } from "./more-meta";
import { MorePage } from "./more-loader";
import type { Play } from "./play";
import { thisWeekTab } from "./ThisWeek";
import { tradeTab } from "./TradeAnalyzer";
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";

/** A page under More: its code is loaded when it is first opened (more-pages.ts). */
function more(page: MoreId): { readonly page: MoreId; readonly tab: LeagueTab } {
  return { page, tab: { ...MORE[page], panel: (props) => h(MorePage, { ...props, page }) } };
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
  }[];
}

export const MORE_GROUPS: readonly MoreGroup[] = [
  {
    title: "The race",
    items: [
      {
        ...more("odds"),
        about: "Who makes the playoffs, who wins the title.",
        icon: "trending-up",
      },
      { ...more("power"), about: "Which teams are strongest right now.", icon: "list-ordered" },
      {
        ...more("luck"),
        about: "Who got wins they didn't earn, and who got robbed.",
        icon: "clover",
      },
      { ...more("rivalries"), about: "Your record against each leaguemate.", icon: "swords" },
    ],
  },
  {
    title: "Looking back",
    items: [
      {
        ...more("story"),
        about: "Every game, awards, and text for the group chat.",
        icon: "book-open",
      },
      { ...more("moves"), about: "Every trade and pickup, graded.", icon: "arrow-left-right" },
      { ...more("whatif"), about: "The standings with the trades switched off.", icon: "undo-2" },
      {
        ...more("regret"),
        about: "Points left on the bench, and losses that cost.",
        icon: "armchair",
      },
      { ...more("recap"), about: "Awards: best trade, best pickup, most active.", icon: "award" },
      { ...more("managers"), about: "Each manager's habits and lineup skill.", icon: "users" },
      {
        ...more("draft"),
        about: "Each team's draft graded on the season.",
        icon: "clipboard-list",
      },
    ],
  },
];

/** A guillotine league's whole race: one row in place of the pages about games. */
const WHOS_LEFT: MoreGroup["items"][number] = {
  ...more("who"),
  about: "Every team, and the week it went out.",
  icon: "list-ordered",
};

const withoutRegret = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: group.items.filter((item) => item.tab.id !== "regret"),
});

/** The rows of a best ball league: nobody sets a lineup, so none is judged. */
const withoutLineups = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: withoutRegret(group).items.map((item) =>
    item.tab.id === "managers" ? { ...item, about: "Each manager's trades and pickups." } : item,
  ),
});

/** The rows under More for this league. `play` is `null` while its kind isn't known: then no
 * row that may have to go is shown. In best ball no one leaves points on the bench. */
export function moreGroups(play: Play | null): readonly MoreGroup[] {
  if (play === "usual") return MORE_GROUPS;
  if (play === "best" || play === "settled") return MORE_GROUPS.map(withoutLineups);
  const guillotine = play === "guillotine";
  return MORE_GROUPS.map((group, i) => ({
    title: group.title,
    items:
      i === 0
        ? guillotine
          ? [WHOS_LEFT]
          : []
        : (guillotine ? group : withoutRegret(group)).items.filter(
            (item) => item.tab.needsOpponents !== true,
          ),
  })).filter((group) => group.items.length > 0);
}

/** A dynasty league's own first row, under its own heading: the tabs count this season only (issue #1567). */
const DYNASTY_ROSTER: MoreGroup["items"][number] = {
  ...more("roster"),
  about: "What your players are worth over the next seasons.",
  icon: "clock",
};

/** {@link moreGroups} with a dynasty league's roster first: the pages under it count one
 * season, and it keeps its players for years. */
export function moreRows(play: Play | null, dynasty: boolean): readonly MoreGroup[] {
  const kept = moreGroups(play);
  // Nothing is added while the league's kind isn't known: the rows would jump.
  if (!dynasty || play === null) return kept;
  return [{ title: "Your players", items: [DYNASTY_ROSTER] }, ...kept];
}

/** Every tab: the buttons first, then what is under More. Ids never change, so alert
 * links keep working. */
export const TABS: readonly LeagueTab[] = [
  ...MAIN_TABS,
  ...MORE_GROUPS.flatMap((group) => group.items.map((item) => item.tab)),
  WHOS_LEFT.tab,
  DYNASTY_ROSTER.tab,
];

/** The page a fresh visit opens on. */
export const FIRST_TAB: LeagueTab = thisWeekTab;

/** True for a page that is opened from the More list. */
export function isMoreTab(id: string): boolean {
  return !MAIN_TABS.some((tab) => tab.id === id);
}

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
