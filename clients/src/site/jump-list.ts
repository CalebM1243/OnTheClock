/**
 * Everywhere site search can take you (site/Jump.tsx): every page, every League tab and page
 * under More, and the few things done from anywhere. Typing narrows the list: each word typed,
 * small ones aside, starts a word of a place's name or of the other words people use for it
 * ("standings" finds Power rankings). Where no place fits them all, those that fit most. Two letters or more also offer to look that name up as a player in
 * your league. No browser globals here.
 */
import type { IconName } from "./Icon";
import { ALSO } from "./search-also";
import { LEAGUE_SEARCH } from "./league-search-rows";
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
  // The pages under More, as each describes itself (league/pages/<page>.json).
  ...LEAGUE_SEARCH.map(([id, label, icon, words, group, line]) =>
    tab(id, label, icon as IconName, words, group, line),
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
    label: "My plan",
    where: "Prep",
    icon: "clipboard-list",
    href: "/app/board/#my-plan",
    words: "rounds money spend picks",
  },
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

/** Words that need not fit, unless nothing else was typed: what a question is made of. */
const SMALL: ReadonlySet<string> = new Set(
  (
    "a am any are at can did do does for get got had has have he him his how i in is it me my of " +
    "on or our should the to us was we what when where which who whos will"
  ).split(" "),
);

/** The words of a question that say what it is about: no small one, and no year ("2027
 * rankings"), which no page has in its name. */
const bigOf = (words: readonly string[]): readonly string[] =>
  words.filter((word) => !SMALL.has(word) && !/^20\d\d$/.test(word));

/** The one of a word typed as many: "injuries" is "injury". */
const one = (word: string): string | null => {
  if (word.length < 4 || !word.endsWith("s")) return null;
  return word.endsWith("ies") ? `${word.slice(0, -3)}y` : word.slice(0, -1);
};

interface Read {
  readonly phrases: readonly string[];
  /** The phrases without their small words: "who should I pick up" is "pick up". */
  readonly asks: readonly string[];
  readonly words: readonly string[];
}

function readOf(place: Place): Read {
  const phrases = (ALSO[place.href ?? place.label] ?? "").split(",");
  const words = wordsOf(`${place.words ?? ""} ${place.where} ${phrases.join(" ")}`);
  const said = [place.label, ...phrases].map(wordsOf);
  return {
    phrases: said.map((p) => p.join(" ")),
    asks: said.map((p) => bigOf(p).join(" ")),
    words,
  };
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

/** A phrase of the place typed whole comes before any fit of single words, and one typed
 * whole but for its small words before the rest. */
const WHOLE = 100;
const ASKED = 50;

interface Scored {
  readonly place: Place;
  readonly fitted: number;
  readonly score: number;
  readonly at: number;
}

function score(asked: readonly string[], typed: string, place: Place, at: number): Scored {
  const { phrases, asks, words } = readOf(place);
  const fits = asked.map((word) => fit(word, place, words));
  // A word that only begins one, and is very short, is not enough to show a place by itself.
  const counted = asked.filter((word, n) => fits[n] !== 0 && word.length >= 3).length;
  const near = asks.includes(asked.join(" ")) ? ASKED : 0;
  const whole = phrases.includes(typed) ? WHOLE : near;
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
  const big = bigOf(all);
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
