/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { luckTab } from "./LuckTab";
import { draftTab } from "./draft-tab";
import { managersTab, movesTab, recapTab } from "./Moves";
import { lineupTab } from "./Lineup";
import { oddsTab } from "./Odds";
import { regretTab } from "./RegretTab";
import { storyTab } from "./StoryTab";
import { rivalriesTab } from "./RivalriesTab";
import { powerTab } from "./PowerRankings";
import { tradeTab } from "./TradeAnalyzer";
import type { IconName } from "../site/Icon";
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";
import { thisWeekTab } from "./ThisWeek";
import { whatifTab } from "./WhatIfTab";

/** The buttons that stay on screen. */
export const MAIN_TABS: readonly LeagueTab[] = [thisWeekTab, lineupTab, waiversTab, tradeTab];

/** The pages under "More", in two groups, each with the question it answers. */
export interface MoreGroup {
  readonly title: string;
  readonly items: readonly {
    readonly tab: LeagueTab;
    readonly about: string;
    readonly icon: IconName;
  }[];
}

export const MORE_GROUPS: readonly MoreGroup[] = [
  {
    title: "The race",
    items: [
      { tab: oddsTab, about: "Who makes the playoffs, who wins the title.", icon: "trending-up" },
      { tab: powerTab, about: "Which teams are strongest right now.", icon: "list-ordered" },
      { tab: luckTab, about: "Who got wins they didn't earn, and who got robbed.", icon: "clover" },
      { tab: rivalriesTab, about: "Your record against each leaguemate.", icon: "swords" },
    ],
  },
  {
    title: "Looking back",
    items: [
      {
        tab: storyTab,
        about: "What happened last week, and a version for the group chat.",
        icon: "book-open",
      },
      { tab: movesTab, about: "Every trade and pickup, graded.", icon: "arrow-left-right" },
      { tab: whatifTab, about: "The standings with the trades switched off.", icon: "undo-2" },
      {
        tab: regretTab,
        about: "Points left on the bench, and losses that cost.",
        icon: "armchair",
      },
      { tab: recapTab, about: "Awards: best trade, best pickup, most active.", icon: "award" },
      { tab: managersTab, about: "Each manager's habits and lineup skill.", icon: "users" },
      { tab: draftTab, about: "Each team's draft graded on the season.", icon: "clipboard-list" },
    ],
  },
];

/** Every tab: the buttons first, then what is under More. Ids never change, so alert
 * links keep working. */
export const TABS: readonly LeagueTab[] = [
  ...MAIN_TABS,
  ...MORE_GROUPS.flatMap((group) => group.items.map((item) => item.tab)),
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
