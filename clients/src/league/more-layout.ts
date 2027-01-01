/**
 * Where each page stands in More (issue #2536): what stands on top now, by the date, and the
 * groups. Each page names its group in its own file.
 */
import { SITE_PAGES } from "../ui/SiteNav";
import { LIST } from "../site/league-list-rows";
import { BESIDE } from "../site/page-more-rows";
import { isSeasonOn, openingThursday, timeOf, weekOf } from "./kickoff";
import type { MoreId } from "./more-meta";

export const SECTIONS = [
  "Your team",
  "Players and the NFL",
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

/** A page beside League as a tile: its address stands for its id. */
export interface BesidePage {
  readonly href: string;
  readonly label: string;
  readonly about: string;
  readonly icon: string;
}

export const BESIDE_SECTION: Section = "Players and the NFL";

/** The pages beside League that fit the time of year (`more` in their own page.json), so
 * someone in League reaches them from More and not only from Everything. `over`: this
 * league's season has ended, whatever the date. A pinned one is there all year. */
export function besidePages(
  now: number,
  over = false,
  pinned: readonly string[] = [],
): readonly BesidePage[] {
  const time = timeOf(now);
  const when = over && time === "season" ? "january" : time;
  return BESIDE.filter(
    ([href, , , , times, inside]) => pinned.includes(href) || (!inside && times.includes(when)),
  ).map(([href, label, about, icon]) => ({
    href,
    label,
    about,
    icon,
  }));
}

/** How many of the pages beside League its own block shows. */
export const BESIDE_SHOWN = 3;

/** The pages under Players in the menu, and the first of them, where "All about players" goes. */
const PLAYERS = SITE_PAGES.find((section) => section.label === "Players");
export const PLAYERS_HREF = PLAYERS?.href ?? "/app/today/";

/** A page under Players: one tap away in the menu and behind "All about players", so the block
 * leaves it out. A search in More still finds it, and it can be pinned. */
export const underPlayers = (id: string): boolean =>
  PLAYERS?.pages.some((page) => page.href === id) ?? false;

/** The week of the NFL season from which fantasy playoffs are on. */
const PLAYOFF_WEEK = 15;

/** What stands on top as full rows. In the season, what decides something next; in the
 * playoffs, the race for the title; after the final and until kickoff, the season looked
 * back on. A page a league doesn't have is left out by the list. `over`: this league's season
 * has ended, whatever the date. */
export function nowPages(now: number, over = false): readonly MoreId[] {
  if (over && isSeasonOn(now)) return ["recap", "awards", "draft"];
  if (!isSeasonOn(now)) {
    // August and early September: leagues are drafting. The preview, how the others draft and
    // the rules; last season's pages stand in their groups.
    const date = new Date(now);
    const drafting = date.getUTCMonth() >= 7 && now < openingThursday(date.getUTCFullYear());
    return drafting ? ["season-preview", "managers", "rules"] : ["recap", "awards", "draft"];
  }
  if (weekOf(now) >= PLAYOFF_WEEK) return ["odds", "who", "standings", "nfl"];
  return ["claims", "standings", "who", "odds", "nfl"];
}
