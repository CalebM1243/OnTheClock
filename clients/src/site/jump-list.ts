/**
 * Everywhere site search can take you (site/Jump.tsx): every page, every League tab and page
 * under More, and the few things done from anywhere. Typing narrows the list: each word typed,
 * small ones aside, starts a word of a place's name or of the other words people use for it
 * ("standings" finds Power rankings). Where no place fits them all, those that fit most. Two letters or more also offer to look that name up as a player in
 * your league. No browser globals here.
 */
import type { IconName } from "./Icon";
import { ALSO } from "./search-also";
import { MORE } from "../league/more-meta";
import { addressOf } from "./page-address";
import { WHY_DIFFER } from "./why-differ";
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
  /** A League tab's group and question on Everything. */
  readonly group?: string;
  readonly line?: string;
}

const LEAGUE = "/app/league/";
/** A League tab, with its group and its question on Everything (everything/entries.ts). */
const tab = (
  id: string,
  label: string,
  icon: IconName,
  words: string,
  group: string,
  line: string,
): Place => ({ label, where: "League", icon, href: `${LEAGUE}#${id}`, words, group, line });
const more = (
  page: keyof typeof MORE,
  icon: IconName,
  words: string,
  group: string,
  line: string,
): Place => tab(MORE[page].id, MORE[page].label, icon, words, group, line);

export const LEAGUE_PLACES: readonly Place[] = [
  tab(
    "week",
    "This week",
    "swords",
    "matchup score opponent home",
    "This week",
    "How is my matchup going?",
  ),
  tab(
    "lineup",
    "Lineup",
    "list-ordered",
    "start sit starters bench swap share picture set on",
    "This week",
    "Who should I start?",
  ),
  tab(
    "waivers",
    "Waivers",
    "plus",
    "pickups free agents add drop claims wire",
    "This week",
    "Who should I pick up?",
  ),
  tab(
    "trade",
    "Trades",
    "arrow-left-right",
    "offer deal analyzer",
    "Your league",
    "Is this trade good for me?",
  ),
  tab(
    "leagues",
    "Your leagues",
    "users",
    "all leagues switch other",
    "Your league",
    "What needs doing in all my leagues?",
  ),
  tab(
    "your-players",
    "Your players",
    "users",
    "every league cheer against exposure",
    "Your league",
    "Who am I cheering for across my leagues?",
  ),
  {
    label: "Sunday on the TV",
    where: "League",
    icon: "swords",
    href: "/app/sunday/",
    words: "big screen scoreboard matchups live full",
    group: "This week",
    line: "Can the TV show our matchups?",
  },
  {
    label: "Defenses and kickers ahead",
    where: "League",
    icon: "plus",
    href: "/app/streamers/",
    words: "weekly defense dst kicker weeks pick up",
    group: "Players",
    line: "Which defense or kicker is next?",
  },
  more(
    "nfl",
    "clock",
    "scores games channel tv kickoff red zone",
    "NFL",
    "Which games are on, and where?",
  ),
  more(
    "allowed",
    "list-ordered",
    "matchup points allowed defense against position",
    "Players",
    "Which defenses give up the most?",
  ),
  more("hurt", "users", "injury injured out questionable ir", "Players", "Who is hurt?"),
  more(
    "players",
    "users",
    "every position free owned points stats",
    "Players",
    "How has every player scored?",
  ),
  more(
    "odds",
    "trending-up",
    "playoffs chances title championship bracket",
    "Your league",
    "Will my team make the playoffs?",
  ),
  more(
    "rules",
    "book-open",
    "scoring settings points ppr deadline spots",
    "Your league",
    "How does my league score?",
  ),
  more(
    "prizes",
    "trophy",
    "money entry fee paid winners payouts",
    "Your league",
    "Who has won what?",
  ),
  more(
    "standings",
    "trophy",
    "table record wins losses points for against place scores hold",
    "Your league",
    "Where do we all stand?",
  ),
  more(
    "rosters",
    "users",
    "all rosters every team who has whom squads depth",
    "Your league",
    "Who is on each team?",
  ),
  more(
    "weekly",
    "trending-up",
    "week by week race results history chart",
    "Your league",
    "Who led after each week?",
  ),
  more(
    "weeks",
    "clock",
    "byes bye week open spots future schedule plan",
    "Your league",
    "Which weeks leave me short?",
  ),
  more(
    "power",
    "list-ordered",
    "rank strongest teams position strength weak",
    "Your league",
    "Which team is strongest?",
  ),
  more("luck", "clover", "schedule lucky robbed", "For fun", "Who has had the luck?"),
  more(
    "injuries",
    "triangle-alert",
    "injury hurt unlucky lost points",
    "Your league",
    "Who have injuries hurt most?",
  ),
  more(
    "rivalries",
    "swords",
    "head to head record against",
    "For fun",
    "How do I do against each team?",
  ),
  more(
    "history",
    "clock",
    "champions all time record past seasons",
    "Your league",
    "Who has won this league before?",
  ),
  more(
    "records",
    "award",
    "highest score biggest win closest game most points",
    "Your league",
    "What are our records?",
  ),
  more(
    "claims",
    "arrow-left-right",
    "claims bids faab who got",
    "Your league",
    "Who won the claims?",
  ),
  more(
    "built",
    "users",
    "drafted picked up share of points",
    "Your league",
    "How was each team built?",
  ),
  more("awards", "trophy", "badges trophies weekly shelf", "Your league", "Who has which awards?"),
  more(
    "story",
    "book-open",
    "last week results awards group chat",
    "This week",
    "What happened last week?",
  ),
  more(
    "moves",
    "arrow-left-right",
    "transactions graded report card",
    "Your league",
    "Which adds and trades paid off?",
  ),
  more("whatif", "undo-2", "without trades", "For fun", "What if we had never traded?"),
  more(
    "regret",
    "armchair",
    "bench points left",
    "For fun",
    "How many points did I leave on the bench?",
  ),
  more(
    "recap",
    "award",
    "awards year share season",
    "After the season",
    "Who won what this season?",
  ),
  more(
    "stars",
    "trophy",
    "best players all star first team",
    "For fun",
    "Who was best at each spot?",
  ),
  more(
    "managers",
    "users",
    "leaguemates habits",
    "Getting ready to draft",
    "How does each manager play?",
  ),
  more(
    "draft",
    "clipboard-list",
    "grades picks steals busts",
    "After the season",
    "Who drafted well?",
  ),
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
  { where: "Guide", icon: "book-open", ...WHY_DIFFER },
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

/** Words that need not fit, unless nothing else was typed. */
const SMALL: ReadonlySet<string> = new Set([
  "a",
  "do",
  "how",
  "i",
  "is",
  "my",
  "of",
  "the",
  "to",
  "what",
  "who",
]);

/** The one of a word typed as many: "injuries" is "injury". */
const one = (word: string): string | null => {
  if (word.length < 4 || !word.endsWith("s")) return null;
  return word.endsWith("ies") ? `${word.slice(0, -3)}y` : word.slice(0, -1);
};

interface Read {
  readonly phrases: readonly string[];
  readonly words: readonly string[];
}

function readOf(place: Place): Read {
  const phrases = (ALSO[place.href ?? place.label] ?? "").split(",");
  const words = wordsOf(`${place.words ?? ""} ${place.where} ${phrases.join(" ")}`);
  return { phrases: [place.label, ...phrases].map((p) => wordsOf(p).join(" ")), words };
}

/** How well one typed word fits a place: 3 starts a word of its name, 2 is inside its name,
 * 1 starts one of its other words, 0 not at all. */
function fit(typed: string, place: Place, words: readonly string[]): number {
  const name = wordsOf(place.label);
  if (name.some((word) => word.startsWith(typed))) return 3;
  if (place.label.toLowerCase().includes(typed)) return 2;
  if (words.some((word) => word.startsWith(typed))) return 1;
  const single = one(typed);
  return single !== null && [...name, ...words].includes(single) ? 1 : 0;
}

/** A phrase of the place typed whole comes before any fit of single words. */
const WHOLE = 100;

interface Scored {
  readonly place: Place;
  readonly fitted: number;
  readonly score: number;
  readonly at: number;
}

function score(asked: readonly string[], typed: string, place: Place, at: number): Scored {
  const { phrases, words } = readOf(place);
  const fits = asked.map((word) => fit(word, place, words));
  // A word that only begins one, and is very short, is not enough to show a place by itself.
  const counted = asked.filter((word, n) => fits[n] !== 0 && word.length >= 3).length;
  const whole = phrases.includes(typed) ? WHOLE : 0;
  const fitted = fits.filter((n) => n > 0).length;
  return {
    place,
    at,
    fitted: fitted === asked.length || counted > 0 ? fitted : 0,
    score: fits.reduce((a, b) => a + b, whole),
  };
}

/** The places that fit what was typed, best first; all of them for nothing typed. Places that
 * fit every word typed, or else the most of them. Equal fits keep the list's order. */
export function find(typed: string, places: readonly Place[] = PLACES): readonly Place[] {
  const all = wordsOf(typed);
  if (all.length === 0) return places;
  const big = all.filter((word) => !SMALL.has(word));
  const asked = big.length > 0 ? big : all;
  const scored = places.map((place, at) => score(asked, all.join(" "), place, at));
  const most = Math.max(0, ...scored.map((s) => s.fitted));
  return scored
    .filter((s) => most > 0 && s.fitted === most)
    .sort((a, b) => b.score - a.score || a.at - b.at)
    .map((s) => s.place);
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

/** Only where the server grades pasted drafts (#2108, the switch grade_draft). */
export const GRADE_PLACE: Place = {
  label: "Grade a draft",
  where: "Page",
  icon: "award",
  href: "/app/grade/",
  words: "sleeper link finished grades",
};

/** What the box lists: the places that fit, then the player look-up. Among places that fit
 * what was typed equally well, those in `first` (opened lately) come first. */
export function listed(
  typed: string,
  grades = false,
  first: readonly Place[] = [],
): readonly Place[] {
  const usual = grades ? [...PLACES, GRADE_PLACE] : PLACES;
  const places =
    typed.trim() === "" ? usual : [...first, ...usual.filter((place) => !first.includes(place))];
  const found = find(typed, places);
  const player = playerPlace(typed);
  return player === null ? found : [...found, player];
}
