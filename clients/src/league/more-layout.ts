/**
 * Where each page stands in More (issue #2536): what stands on top now, by the date, and the
 * group of every page. A new page under More must be given a group here.
 */
import { isSeasonOn, openingThursday } from "./kickoff";
import type { MoreId } from "./more-meta";

export const SECTIONS = [
  "Your team",
  "The league",
  "The season so far",
  "Look back",
  "Rules and settings",
] as const;

export type Section = (typeof SECTIONS)[number];

export const SECTION_OF: Readonly<Record<MoreId, Section>> = {
  roster: "Your team",
  regret: "Your team",
  weeks: "Your team",
  hurt: "Your team",
  rivalries: "Your team",
  players: "Your team",
  standings: "The league",
  rosters: "The league",
  prizes: "The league",
  odds: "The league",
  power: "The league",
  claims: "The league",
  moves: "The league",
  managers: "The league",
  compare: "The league",
  who: "The league",
  nfl: "The season so far",
  allowed: "The season so far",
  weekly: "The season so far",
  luck: "The season so far",
  injuries: "The season so far",
  story: "The season so far",
  awards: "The season so far",
  stars: "The season so far",
  built: "The season so far",
  history: "Look back",
  records: "Look back",
  recap: "Look back",
  draft: "Look back",
  whatif: "Look back",
  rules: "Rules and settings",
};

/** The week of the NFL season from which fantasy playoffs are on. */
const PLAYOFF_WEEK = 15;
const WEEK_MS = 7 * 86_400_000;

/** What stands on top as full rows. In the season, what decides something next; in the
 * playoffs, the race for the title; after the final and until kickoff, the season looked
 * back on. A page a league doesn't have is left out by the list. */
export function nowPages(now: number): readonly MoreId[] {
  if (!isSeasonOn(now)) return ["recap", "awards", "draft"];
  const opening = openingThursday(new Date(now).getUTCFullYear());
  // In January the season that is on opened the year before.
  const start = now >= opening ? opening : openingThursday(new Date(now).getUTCFullYear() - 1);
  const week = Math.floor((now - start) / WEEK_MS) + 1;
  if (week >= PLAYOFF_WEEK) return ["odds", "who", "standings", "nfl"];
  return ["claims", "standings", "who", "odds", "nfl"];
}
