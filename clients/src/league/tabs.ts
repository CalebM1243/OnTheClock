/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { luckTab } from "./LuckTab";
import { draftTab } from "./draft-tab";
import { managersTab, movesTab, recapTab } from "./Moves";
import { lineupTab } from "./Lineup";
import { oddsTab } from "./Odds";
import { regretTab } from "./RegretTab";
import { rivalriesTab } from "./RivalriesTab";
import { powerTab } from "./PowerRankings";
import { tradeTab } from "./TradeAnalyzer";
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";
import { whatifTab } from "./WhatIfTab";

export const TABS: readonly LeagueTab[] = [
  waiversTab,
  lineupTab,
  movesTab,
  whatifTab,
  regretTab,
  luckTab,
  recapTab,
  managersTab,
  rivalriesTab,
  oddsTab,
  draftTab,
  powerTab,
  tradeTab,
];

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
