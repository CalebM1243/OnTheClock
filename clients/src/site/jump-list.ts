/**
 * Everywhere site search can take you (site/Jump.tsx): every page, every League tab and page
 * under More, and the few things done from anywhere. Typing narrows the list: each word typed,
 * small ones aside, starts a word of a place's name or of the other words people use for it
 * ("standings" finds Power rankings). Where no place fits them all, those that fit most. Two letters or more also offer to look that name up as a player in
 * your league. No browser globals here.
 */
import type { IconName } from "./Icon";
import { ALSO, MISSING_PLACES } from "./search-also";
import { MORE } from "../league/more-meta";
import { ALL_PAGES, PROBLEM_HREF } from "../ui/SiteNav";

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

const PAGE_EXTRA: Record<string, { readonly icon: IconName; readonly words: string }> = {
  panel: { icon: "list-ordered", words: "draft live room picks" },
  board: { icon: "clipboard-list", words: "tiers rankings players prep" },
  rookies: { icon: "users", words: "rookie class new players" },
  practice: { icon: "timer", words: "mock draft" },
  keepers: { icon: "check", words: "keep" },
  scouting: { icon: "users", words: "leaguemates report tendencies" },
  cheatsheet: { icon: "printer", words: "cheat sheet print" },
  "draft-order": { icon: "list-ordered", words: "lottery random picker draw odds commissioner" },
  schedule: { icon: "clock", words: "nfl schedule bye byes strength playoff weeks opponents grid" },
  teams: { icon: "users", words: "nfl depth chart injury hurt backup next up bye" },
  scoring: { icon: "trending-up", words: "ppr superflex te premium rankings values my league" },
  stats: { icon: "trending-up", words: "results proof accuracy" },
  strategies: { icon: "trending-up", words: "zero rb hero" },
  rewind: { icon: "undo-2", words: "replay rewind" },
  guide: { icon: "book-open", words: "help how to" },
  dynasty: { icon: "arrow-left-right", words: "trade chart values" },
  rankings: { icon: "list-ordered", words: "start this week rest of season best players" },
  account: { icon: "users", words: "settings sign out alerts profile" },
};

const SECTION: Record<string, string> = {
  board: "Prep",
  rookies: "Prep",
  practice: "Prep",
  keepers: "Prep",
  scouting: "Prep",
  cheatsheet: "Prep",
  strategies: "How it did",
  rewind: "How it did",
};

const TRADE_CHECK: Place = {
  label: "Trade check",
  where: "Page",
  icon: "arrow-left-right",
  href: "/app/trade-check/",
  words: "trade calculator analyzer offer deal",
};

const PAGE_PLACES: readonly Place[] = ALL_PAGES.filter((p) => p.page !== "league").map((p) => ({
  label: p.page === "cheatsheet" ? "Cheat sheet" : p.label,
  where: SECTION[p.page] ?? "Page",
  icon: PAGE_EXTRA[p.page]?.icon ?? "circle",
  href: p.href,
  words: PAGE_EXTRA[p.page]?.words ?? "",
}));

/** Parts of a page, and pages kept out of the menu, that people ask for by name. */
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
  {
    label: "Handcuffs",
    where: "How it did",
    icon: "users",
    href: "/app/handcuffs/",
    words: "backup running back injury",
  },
  {
    label: "Guillotine calculator",
    where: "Page",
    icon: "timer",
    href: "/app/guillotine/",
    words: "survive chance chopped knockout lowest score",
  },
];

const OTHER_PLACES: readonly Place[] = [
  {
    label: "Playing time",
    where: "Page",
    icon: "trending-up",
    href: "/app/roles/",
    words: "snaps targets carries usage share trends role",
  },
  {
    label: "Who went where",
    where: "Page",
    icon: "arrow-left-right",
    href: "/app/moves/",
    words: "changed clubs moves signed cut",
  },
  {
    label: "Touchdown luck",
    where: "Page",
    icon: "trending-up",
    href: "/app/touchdowns/",
    words: "regression expected scored",
  },
  {
    label: "Who should I start?",
    where: "Page",
    icon: "list-ordered",
    href: "/app/start/",
    words: "compare players",
  },
  {
    label: "Game weather",
    where: "Page",
    icon: "clock",
    href: "/app/outlook/",
    words: "rain expected points forecast temperature",
  },
  {
    label: "Host a draft",
    where: "Prep",
    icon: "users",
    href: "/app/host/",
    words: "living room tv board offline type picks party",
  },
  {
    label: "How long out",
    where: "Page",
    icon: "clock",
    href: "/app/how-long-out/",
    words: "injury hurt injured hamstring knee return weeks",
  },
  {
    label: "What's new",
    where: "Page",
    icon: "clock",
    href: "/app/new/",
    words: "changes updates",
  },
  {
    label: "Report a problem",
    where: "Page",
    icon: "triangle-alert",
    href: PROBLEM_HREF,
    words: "bug broken wrong feedback contact",
  },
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
  TRADE_CHECK,
  ...OTHER_PLACES,
  ...MISSING_PLACES,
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

/** What the box lists: the places that fit, then the player look-up. */
export function listed(typed: string, grades = false): readonly Place[] {
  const places = grades ? [...PLACES, GRADE_PLACE] : PLACES;
  const found = find(typed, places);
  const player = playerPlace(typed);
  return player === null ? found : [...found, player];
}
