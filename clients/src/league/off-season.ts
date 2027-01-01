/** Lineup, Waivers, Trades and This week of a league whose season is over. Each of them
 * hands its notice to the page the league state gate provides (DraftGate); without one the
 * notice stands as it is. */
import { createContext, type JSX } from "preact";
import { useEffect } from "preact/hooks";

import type { TabProps } from "./types";

/** The sentence when only the league's own state says so, not a page's answer. */
export const SEASON_OVER = "This season is over";

/** What the first tab is called from then on. */
export const OFF_SEASON = "Off-season";

/** What stands in the tab's place, given the sentence the tab would show by itself. */
export type OffSeasonPage = (message: string) => JSX.Element;

export const OffSeasonContext = createContext<OffSeasonPage | null>(null);

/** Tells the page around the tabs, which names its first tab after it. */
export function useOffSeason(props: Pick<TabProps, "onOffSeason">): void {
  useEffect(() => props.onOffSeason?.(), []);
}
