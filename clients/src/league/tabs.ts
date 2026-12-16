/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { draftTab } from "./draft-tab";
import { managersTab, movesTab, recapTab } from "./Moves";
import { rivalriesTab } from "./RivalriesTab";
import { powerTab } from "./PowerRankings";
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";
import { whatifTab } from "./WhatIfTab";

export const TABS: readonly LeagueTab[] = [
  waiversTab,
  movesTab,
  whatifTab,
  recapTab,
  managersTab,
  rivalriesTab,
  draftTab,
  powerTab,
];

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
