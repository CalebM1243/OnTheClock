/**
 * Everywhere site search can take you (site/Jump.tsx): every page, every League tab and page
 * under More, and the few things done from anywhere. Typing narrows the list: each word typed
 * must start a word of a place's name or of the other words people use for it ("standings"
 * finds Power rankings). Two letters or more also offer to look that name up as a player in
 * your league. No browser globals here.
 */
import type { IconName } from "./Icon";
import type { Lately } from "./lately-opened";
import { MORE } from "../league/more-meta";
import { addressOf } from "./page-address";
import { SEARCH } from "./page-search-rows";

export interface Place {
  readonly label: string;
  /** Where it is, said after the name: "League", "Prep". */
  readonly where: string;
  readonly icon: IconName;
  /** An address, or something done here and now. */
  readonly href?: string;
  readonly act?: "light" | "dark";
  /** Other words for it, never shown. */
  readonly words?: string;
}

const LEAGUE = "/app/league/";
const tab = (id: string, label: string, icon: IconName, words: string): Place => ({
  label,
  where: "League",
  icon,
  href: `${LEAGUE}#${id}`,
  words,
});
const more = (page: keyof typeof MORE, icon: IconName, words: string): Place =>
  tab(MORE[page].id, MORE[page].label, icon, words);

const LEAGUE_PLACES: readonly Place[] = [
  tab("week", "This week", "swords", "matchup score opponent home"),
  tab("lineup", "Lineup", "list-ordered", "start sit starters bench swap share picture set on"),
  tab("waivers", "Waivers", "plus", "pickups free agents add drop claims wire"),
  tab("trade", "Trades", "arrow-left-right", "offer deal analyzer"),
  tab("leagues", "Your leagues", "users", "all leagues switch other"),
  tab("your-players", "Your players", "users", "every league cheer against exposure"),
  {
    label: "Sunday on the TV",
    where: "League",
    icon: "swords",
    href: "/app/sunday/",
    words: "big screen scoreboard matchups live full",
  },
  {
    label: "Defenses and kickers ahead",
    where: "League",
    icon: "plus",
    href: "/app/streamers/",
    words: "weekly defense dst kicker weeks pick up",
  },
  more("nfl", "clock", "scores games channel tv kickoff red zone"),
  more("allowed", "list-ordered", "matchup points allowed defense against position"),
  more("players", "users", "every position free owned points stats"),
  more("odds", "trending-up", "playoffs chances title championship bracket"),
  more("rules", "book-open", "scoring settings points ppr deadline spots"),
  more("standings", "trophy", "table record wins losses points for against place scores hold"),
  more("weeks", "clock", "byes bye week open spots future schedule plan"),
  more("power", "list-ordered", "rank strongest teams position strength weak"),
  more("luck", "clover", "schedule lucky robbed"),
  more("rivalries", "swords", "head to head record against"),
  more("history", "clock", "champions all time record past seasons"),
  more("story", "book-open", "last week results awards group chat"),
  more("moves", "arrow-left-right", "transactions graded report card"),
  more("whatif", "undo-2", "without trades"),
  more("regret", "armchair", "bench points left"),
  more("recap", "award", "awards year share season"),
  more("managers", "users", "leaguemates habits"),
  more("draft", "clipboard-list", "grades picks steals busts"),
];

// The pages beside League, as each describes itself (dashboard/<page>/page.json).
const PAGE_PLACES: readonly Place[] = SEARCH.map(([folder, label, where, icon, words]) => ({
  label,
  where,
  icon: icon as IconName,
  href: addressOf(folder),
  words,
}));

/** Parts of a page that people ask for by name. */
const INSIDE_PLACES: readonly Place[] = [
  {
    label: "Dynasty movers",
    where: "Dynasty",
    icon: "trending-up",
    href: "/app/dynasty/#movers",
    words: "risers fallers rising falling values",
  },
  {
    label: "Your messages",
    where: "Account",
    icon: "clock",
    href: "/app/account/#alert-messages",
    words: "alerts again read missed notifications",
  },
];

const OTHER_PLACES: readonly Place[] = [
  {
    label: "Light colors",
    where: "Do it now",
    icon: "circle",
    act: "light",
    words: "theme mode day",
  },
  {
    label: "Dark colors",
    where: "Do it now",
    icon: "circle",
    act: "dark",
    words: "theme mode night",
  },
];

/** Every place, in the order shown before anything is typed. */
export const PLACES: readonly Place[] = [
  ...LEAGUE_PLACES,
  ...PAGE_PLACES,
  ...INSIDE_PLACES,
  ...OTHER_PLACES,
];

const wordsOf = (text: string): readonly string[] =>
  text
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((word) => word !== "");

/** How well one typed word fits a place: 3 starts a word of its name, 2 is inside its name,
 * 1 starts one of its other words, 0 not at all. */
function fit(typed: string, place: Place): number {
  if (wordsOf(place.label).some((word) => word.startsWith(typed))) return 3;
  if (place.label.toLowerCase().includes(typed)) return 2;
  if (wordsOf(`${place.words ?? ""} ${place.where}`).some((word) => word.startsWith(typed)))
    return 1;
  return 0;
}

/** The places that fit what was typed, best first; all of them for nothing typed. Every
 * typed word has to fit. Equal fits keep the list's order. */
export function find(typed: string, places: readonly Place[] = PLACES): readonly Place[] {
  const asked = wordsOf(typed);
  if (asked.length === 0) return places;
  const scored: { readonly place: Place; readonly score: number; readonly at: number }[] = [];
  places.forEach((place, at) => {
    const fits = asked.map((word) => fit(word, place));
    if (fits.every((n) => n > 0)) scored.push({ place, score: fits.reduce((a, b) => a + b), at });
  });
  return scored.sort((a, b) => b.score - a.score || a.at - b.at).map((s) => s.place);
}

/** Only where the server grades pasted drafts (#2108, the switch grade_draft). */
export const GRADE_PLACE: Place = {
  label: "Grade a draft",
  where: "Page",
  icon: "award",
  href: "/app/grade/",
  words: "sleeper link finished grades",
};

/** What a person had open last, as places. A page no longer listed here is left out. */
export function latelyPlaces(
  opened: Lately,
  here: string | null,
): { readonly players: readonly Place[]; readonly pages: readonly Place[] } {
  return {
    players: opened.players.map((one) => ({
      label: one.name,
      where: [one.position, one.team].filter(Boolean).join(" · "),
      icon: "users",
      href: `${LEAGUE}#player/${encodeURIComponent(one.name)}`,
    })),
    pages: opened.pages
      .filter((href) => href !== here)
      .flatMap((href) => PLACES.find((place) => place.href === href) ?? []),
  };
}

/** What the box lists for what was typed: the places that fit, then the player look-up. */
export function listed(
  typed: string,
  grades = false,
  usual: readonly Place[] = PLACES,
): readonly Place[] {
  const places = grades ? [...usual, GRADE_PLACE] : usual;
  const player = playerPlace(typed);
  return player === null ? find(typed, places) : [...find(typed, places), player];
}

/** How many of each search begins with. */
const PLAYERS_SHOWN = 5;
const PAGES_SHOWN = 3;

export interface Group {
  readonly title: string | null;
  readonly places: readonly Place[];
}

/** What the box shows. With nothing typed: the players and pages opened last, then the
 * rest of the usual list. While typing: one list, those opened lately first among equals. */
export function groups(
  typed: string,
  opened: ReturnType<typeof latelyPlaces>,
  grades = false,
): readonly Group[] {
  if (wordsOf(typed).length === 0) {
    const players = opened.players.slice(0, PLAYERS_SHOWN);
    const pages = opened.pages.slice(0, PAGES_SHOWN);
    const rest = listed("", grades).filter((place) => !pages.includes(place));
    const lead = [
      { title: "Players you opened", places: players },
      { title: "Pages you opened", places: pages },
    ].filter((group) => group.places.length > 0);
    return [...lead, { title: lead.length > 0 ? "Everywhere" : null, places: rest }];
  }
  const first = [...opened.players, ...opened.pages];
  const all = [...first, ...PLACES.filter((place) => !first.includes(place))];
  return [{ title: null, places: listed(typed, grades, all) }];
}

/** Fewer letters than this name no player. */
const NAME_LEAST = 2;
const NAME_MOST = 80;

/** The last row once a name could be meant: Waivers looks him up and opens his player view. */
export function playerPlace(typed: string): Place | null {
  const name = typed.trim().replace(/\s+/g, " ");
  if (name.length < NAME_LEAST || name.length > NAME_MOST || !/[a-z]/i.test(name)) return null;
  return {
    label: `Look up \u201c${name}\u201d`,
    where: "Player in your league",
    icon: "search",
    href: `${LEAGUE}#player/${encodeURIComponent(name)}`,
  };
}
