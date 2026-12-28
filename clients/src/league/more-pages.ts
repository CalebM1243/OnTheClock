/** The pages under More, loaded as one extra script when one is wanted (more-loader.tsx),
 * so the four tabs open without them (issue #1072). Import this only with `import()`. */
import { draftTab } from "./draft-tab";
import { historyTab } from "./LeagueHistory";
import { luckTab } from "./LuckTab";
import type { MoreId } from "./more-meta";
import { nflTab } from "./NflGames";
import { managersTab, movesTab, recapTab } from "./MovesPanel";
import { playersTab } from "./AllPlayers";
import { oddsTab } from "./Odds";
import { powerTab } from "./PowerRankings";
import { rulesTab } from "./LeagueRules";
import { rostersTab } from "./AllRosters";
import { regretTab } from "./RegretTab";
import { rosterTab } from "./RosterTab";
import { rivalriesTab } from "./RivalriesTab";
import { standingsTab } from "./StandingsTab";
import { weeklyTab } from "./MovesPanel";
import { storyTab } from "./StoryTab";
import type { LeagueTab } from "./types";
import { weeksTab } from "./WeeksAhead";
import { whatifTab } from "./WhatIfTab";
import { whosLeftTab } from "./WhosLeft";

export const PAGES: Readonly<Record<MoreId, LeagueTab>> = {
  nfl: nflTab,
  players: playersTab,
  who: whosLeftTab,
  rules: rulesTab,
  rosters: rostersTab,
  standings: standingsTab,
  weekly: weeklyTab,
  weeks: weeksTab,
  odds: oddsTab,
  power: powerTab,
  luck: luckTab,
  rivalries: rivalriesTab,
  history: historyTab,
  story: storyTab,
  moves: movesTab,
  whatif: whatifTab,
  regret: regretTab,
  recap: recapTab,
  managers: managersTab,
  draft: draftTab,
  roster: rosterTab,
};
