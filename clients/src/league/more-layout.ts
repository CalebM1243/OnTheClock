/**
 * Where each page stands in More (issue #2536): what stands on top now, by the date, and the
 * groups. Each page names its group in its own file.
 */
import { LIST } from "../site/league-list-rows";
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

/** Each page's group, from its own file (pages/<page>.json). */
export const SECTION_OF: Readonly<Record<MoreId, Section>> = Object.fromEntries(
  LIST.map(([page, , , , , section]) => [page, section as Section]),
);

/** The week of the NFL season from which fantasy playoffs are on. */
const PLAYOFF_WEEK = 15;
const WEEK_MS = 7 * 86_400_000;

/** What stands on top as full rows. In the season, what decides something next; in the
 * playoffs, the race for the title; after the final and until kickoff, the season looked
 * back on. A page a league doesn't have is left out by the list. */
export function nowPages(now: number): readonly MoreId[] {
  if (!isSeasonOn(now)) {
    // August and early September: leagues are drafting, and the preview is what is new.
    const date = new Date(now);
    const drafting = date.getUTCMonth() >= 7 && now < openingThursday(date.getUTCFullYear());
    return drafting ? ["season-preview", "draft", "recap"] : ["recap", "awards", "draft"];
  }
  const opening = openingThursday(new Date(now).getUTCFullYear());
  // In January the season that is on opened the year before.
  const start = now >= opening ? opening : openingThursday(new Date(now).getUTCFullYear() - 1);
  const week = Math.floor((now - start) / WEEK_MS) + 1;
  if (week >= PLAYOFF_WEEK) return ["odds", "who", "standings", "nfl"];
  return ["claims", "standings", "who", "odds", "nfl"];
}
