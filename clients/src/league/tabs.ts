/** The league page's tabs, in button order. One line per tab: see `LeagueTab` in types.ts. */
import { h } from "preact";

import type { IconName } from "../site/Icon";
import { lineupTab, tradeTab, waiversTab } from "./later-tabs";
import { MORE, type MoreId } from "./more-meta";
import { MorePage } from "./more-loader";
import { SOME_MOVES, type NoMoves, type Play } from "./play";
import { thisWeekTab } from "./ThisWeek";
import type { LeagueTab } from "./types";

/** A page under More: its code is loaded when it is first opened (more-pages.ts). */
function more(page: MoreId): { readonly page: MoreId; readonly tab: LeagueTab } {
  return { page, tab: { ...MORE[page], panel: (props) => h(MorePage, { ...props, page }) } };
}

/** The buttons that stay on screen. */
export const MAIN_TABS: readonly LeagueTab[] = [thisWeekTab, lineupTab, waiversTab, tradeTab];

/** The pages under "More", in two groups, each with the question it answers. */
export interface MoreGroup {
  readonly title: string;
  readonly items: readonly {
    readonly page: MoreId;
    readonly tab: LeagueTab;
    readonly about: string;
    readonly icon: IconName;
  }[];
}

export const MORE_GROUPS: readonly MoreGroup[] = [
  {
    // The NFL's own games, for every kind of league (issue #2035).
    title: "This week",
    items: [
      { ...more("nfl"), about: "Scores, channels and who's playing.", icon: "clock" },
      { ...more("claims"), about: "Who got whom, and for how much.", icon: "arrow-left-right" },
      { ...more("allowed"), about: "Points each defense has given up.", icon: "list-ordered" },
      { ...more("hurt"), about: "Hurt players, yours first.", icon: "users" },
    ],
  },
  {
    title: "The race",
    items: [
      { ...more("standings"), about: "Every team's record and points.", icon: "trophy" },
      { ...more("weeks"), about: "Byes and open spots in the weeks to come.", icon: "clock" },
      { ...more("rosters"), about: "Every team's players, side by side.", icon: "list-ordered" },
      {
        ...more("odds"),
        about: "Playoff and title chances.",
        icon: "trending-up",
      },
      { ...more("power"), about: "Which teams are strongest right now.", icon: "list-ordered" },
      { ...more("weekly"), about: "The season's table as a race.", icon: "trending-up" },
      {
        ...more("luck"),
        about: "Wins that luck gave or took.",
        icon: "clover",
      },
      { ...more("injuries"), about: "Points lost to players out hurt.", icon: "triangle-alert" },
      { ...more("prizes"), about: "Who has paid and who has won what.", icon: "trophy" },
      { ...more("rules"), about: "Scoring, spots and playoffs.", icon: "book-open" },
    ],
  },
  {
    title: "Looking back",
    items: [
      { ...more("rivalries"), about: "Your record against each leaguemate.", icon: "swords" },
      { ...more("history"), about: "Champions and all-time records.", icon: "clock" },
      { ...more("records"), about: "The best weeks, wins and games.", icon: "award" },
      {
        ...more("story"),
        about: "Every game and award, to share.",
        icon: "book-open",
      },
      { ...more("awards"), about: "What each team has won, week by week.", icon: "trophy" },
      { ...more("moves"), about: "Every trade and pickup, graded.", icon: "arrow-left-right" },
      { ...more("whatif"), about: "Standings without the trades.", icon: "undo-2" },
      {
        ...more("regret"),
        about: "Points left on the bench.",
        icon: "armchair",
      },
      { ...more("recap"), about: "The season's awards.", icon: "award" },
      { ...more("built"), about: "Where each team's points came from.", icon: "users" },
      { ...more("stars"), about: "The best starter at every spot.", icon: "trophy" },
      { ...more("managers"), about: "Each manager's habits and lineup skill.", icon: "users" },
      {
        ...more("draft"),
        about: "Drafts, graded on the season.",
        icon: "clipboard-list",
      },
    ],
  },
];

/** A guillotine league's whole race: one row in place of the pages about games. */
const WHOS_LEFT: MoreGroup["items"][number] = {
  ...more("who"),
  about: "Every team, and the week it went out.",
  icon: "list-ordered",
};

const withoutRegret = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: group.items.filter((item) => item.tab.id !== "regret"),
});

const BEST_BALL_MANAGERS = "Each manager's trades and pickups.";

/** The rows of a best ball league: nobody sets a lineup, so none is judged. */
const withoutLineups = (group: MoreGroup): MoreGroup => ({
  ...group,
  items: withoutRegret(group).items.map((item) =>
    item.tab.id === "managers" ? { ...item, about: BEST_BALL_MANAGERS } : item,
  ),
});

/** The rows under More for this league. `play` is `null` while its kind isn't known: then no
 * row that may have to go is shown. In best ball no one leaves points on the bench. */
export function moreGroups(play: Play | null): readonly MoreGroup[] {
  if (play === "usual") return MORE_GROUPS;
  if (play === "best" || play === "settled") return MORE_GROUPS.map(withoutLineups);
  const guillotine = play === "guillotine";
  const weeks = MORE_GROUPS.flatMap((group) => group.items).filter((item) => item.page === "weeks");
  return MORE_GROUPS.map((group) => ({
    title: group.title,
    items:
      group.title === "The race"
        ? guillotine
          ? [WHOS_LEFT, ...weeks, ...group.items.filter((item) => item.page === "rules")]
          : []
        : (guillotine ? group : withoutRegret(group)).items.filter(
            (item) => item.tab.needsOpponents !== true,
          ),
  })).filter((group) => group.items.length > 0);
}

/** A dynasty league's own first row, under its own heading: the tabs count this season only (issue #1567). */
const DYNASTY_ROSTER: MoreGroup["items"][number] = {
  ...more("roster"),
  about: "What your players are worth over the next seasons.",
  icon: "clock",
};

type Row = MoreGroup["items"][number];

/** A row as it reads in a league whose season can hold no trade, no pickup or neither;
 * `null`: the page could never hold anything, so the row goes (issue #1743). The tab ids
 * stay in {@link TABS}, so an old link still opens the page. */
function withoutMoves(item: Row, no: NoMoves): Row | null {
  const neither = no.trades && no.pickups;
  switch (item.page) {
    case "whatif":
      return no.trades ? null : item;
    case "moves":
      if (neither) return null;
      if (no.trades) return { ...item, about: "Every pickup, graded." };
      return no.pickups ? { ...item, about: "Every trade, graded." } : item;
    case "managers":
      if (!neither) return item;
      // Best ball's row is about trades and pickups only: with neither it says nothing.
      return item.about === BEST_BALL_MANAGERS
        ? null
        : { ...item, about: "Each manager's lineup skill." };
    case "recap":
      if (neither) return { ...item, about: "Awards: champion, luckiest team, draft steal." };
      if (no.trades) return { ...item, about: "Awards: best pickup, most active manager." };
      return no.pickups ? { ...item, about: "Awards: best trade, most active manager." } : item;
    default:
      return item;
  }
}

/** {@link moreGroups} with a dynasty league's roster first: the pages under it count one
 * season, and it keeps its players for years. `no`: what the league's season can never
 * hold; a page about nothing else is left out. */
export function moreRows(
  play: Play | null,
  dynasty: boolean,
  no: NoMoves = SOME_MOVES,
): readonly MoreGroup[] {
  const all = moreGroups(play);
  const kept =
    no.trades || no.pickups
      ? all
          .map((group) => ({
            ...group,
            items: group.items.flatMap((item) => withoutMoves(item, no) ?? []),
          }))
          .filter((group) => group.items.length > 0)
      : all;
  // Nothing is added while the league's kind isn't known: the rows would jump.
  if (!dynasty || play === null) return kept;
  return [{ title: "Your players", items: [DYNASTY_ROSTER] }, ...kept];
}

/** Every tab: the buttons first, then what is under More. Ids never change, so alert
 * links keep working. */
export const TABS: readonly LeagueTab[] = [
  ...MAIN_TABS,
  ...MORE_GROUPS.flatMap((group) => group.items.map((item) => item.tab)),
  WHOS_LEFT.tab,
  DYNASTY_ROSTER.tab,
  // Opened from Waivers and from a team's view, not from a row under More.
  more("players").tab,
  more("compare").tab,
];

/** The page a fresh visit opens on. */
export const FIRST_TAB: LeagueTab = thisWeekTab;

/** Pages opened from one of the four tabs, by the tab each goes back to. */
export const UNDER: Readonly<Partial<Record<string, string>>> = { [MORE.players.id]: "waivers" };

/** True for a page that is opened from the More list, or lies past it in the row. */
export function isMoreTab(id: string): boolean {
  return !MAIN_TABS.some((tab) => tab.id === id);
}

/** The shared styles followed by every tab's own. */
export function tabsCss(): string {
  return TABS.map((tab) => tab.css ?? "").join("");
}
