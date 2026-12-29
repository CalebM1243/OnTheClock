/** The code of each page under More: a script of its own, fetched when that page is opened and
 * not before (more-loader.tsx), so the four tabs open without any of them (issue #1072) and
 * one page doesn't cost the other seventeen. A renamed file is renamed in
 * site/early-start.ts too (the build fails until it is). */
import type { MoreId } from "./more-meta";
import type { LeagueTab } from "./types";
export const PAGE_CODE: Readonly<Record<MoreId, () => Promise<LeagueTab>>> = {
  nfl: () => import("./NflGames").then((code) => code.nflTab),
  allowed: () => import("./Allowed").then((code) => code.allowedTab),
  hurt: () => import("./Hurt").then((code) => code.hurtTab),
  players: () => import("./AllPlayers").then((code) => code.playersTab),
  who: () => import("./WhosLeft").then((code) => code.whosLeftTab),
  rules: () => import("./LeagueRules").then((code) => code.rulesTab),
  rosters: () => import("./AllRosters").then((code) => code.rostersTab),
  standings: () => import("./StandingsTab").then((code) => code.standingsTab),
  weekly: () => import("./MovesPanel").then((code) => code.weeklyTab),
  weeks: () => import("./WeeksAhead").then((code) => code.weeksTab),
  odds: () => import("./Odds").then((code) => code.oddsTab),
  power: () => import("./PowerRankings").then((code) => code.powerTab),
  luck: () => import("./LuckTab").then((code) => code.luckTab),
  injuries: () => import("./InjuryTab").then((code) => code.injuryTab),
  rivalries: () => import("./RivalriesTab").then((code) => code.rivalriesTab),
  history: () => import("./LeagueHistory").then((code) => code.historyTab),
  records: () => import("./RecordBook").then((code) => code.recordsTab),
  claims: () => import("./ClaimsNight").then((code) => code.claimsTab),
  built: () => import("./Built").then((code) => code.builtTab),
  awards: () => import("./Awards").then((code) => code.awardsTab),
  prizes: () => import("./Prizes").then((code) => code.prizesTab),
  story: () => import("./StoryTab").then((code) => code.storyTab),
  moves: () => import("./MovesPanel").then((code) => code.movesTab),
  whatif: () => import("./WhatIfTab").then((code) => code.whatifTab),
  regret: () => import("./RegretTab").then((code) => code.regretTab),
  recap: () => import("./MovesPanel").then((code) => code.recapTab),
  stars: () => import("./AllLeagueTab").then((code) => code.allLeagueTab),
  managers: () => import("./MovesPanel").then((code) => code.managersTab),
  draft: () => import("./draft-tab").then((code) => code.draftTab),
  compare: () => import("./TwoTeams").then((code) => code.compareTab),
  roster: () => import("./RosterTab").then((code) => code.rosterTab),
};
