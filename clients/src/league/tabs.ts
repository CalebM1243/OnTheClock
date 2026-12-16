/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { managersTab, movesTab, recapTab, tradeTab } from "./Moves";
import type { LeagueTab } from "./types";
import { waiversTab } from "./Waivers";

export const TABS: readonly LeagueTab[] = [waiversTab, movesTab, recapTab, managersTab, tradeTab];

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
