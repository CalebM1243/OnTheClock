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
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";
import { whatifTab } from "./WhatIfTab";

/** The buttons that stay on screen. A fifth ("This week") joins them in the next change. */
export const MAIN_TABS: readonly LeagueTab[] = [lineupTab, waiversTab, tradeTab];

/** The pages under "More", in two groups, each with the question it answers. */
export interface MoreGroup {
  readonly title: string;
  readonly items: readonly { readonly tab: LeagueTab; readonly about: string }[];
}

export const MORE_GROUPS: readonly MoreGroup[] = [
  {
    title: "The race",
    items: [
      { tab: oddsTab, about: "Each team's chance to make the playoffs and win the title." },
      { tab: powerTab, about: "Which teams are strongest, counting recent weeks more." },
      { tab: luckTab, about: "Who got wins their scores didn't earn, and who got robbed." },
      { tab: rivalriesTab, about: "Your record against each leaguemate over the seasons." },
    ],
  },
  {
    title: "Looking back",
    items: [
      {
        tab: storyTab,
        about: "What happened last week: every game, awards, and a version for the group chat.",
      },
      { tab: movesTab, about: "Every trade and pickup, graded on the league's real weeks." },
      { tab: whatifTab, about: "How the standings look with the trades switched off." },
      { tab: regretTab, about: "Points each team left on its bench, and losses that cost." },
      { tab: recapTab, about: "Awards: best trade, best pickup, most active manager." },
      { tab: managersTab, about: "Each manager's habits and how well they set lineups." },
      { tab: draftTab, about: "Each team's draft graded on how the season went." },
    ],
  },
];

/** Every tab: the buttons first, then what is under More. Ids never change, so alert
 * links keep working. */
export const TABS: readonly LeagueTab[] = [
  ...MAIN_TABS,
  ...MORE_GROUPS.flatMap((group) => group.items.map((item) => item.tab)),
];

/** The page a fresh visit opens on. ("This week" takes this place in the next change.) */
export const FIRST_TAB: LeagueTab = lineupTab;

/** True for a page that is opened from the More list. */
export function isMoreTab(id: string): boolean {
  return !MAIN_TABS.some((tab) => tab.id === id);
}

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
