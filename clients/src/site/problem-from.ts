/**
 * Where a problem report was written from, and the short facts the report page sends
 * about the browser (issue #1162).
 *
 * A report names its place with a name from a fixed list, never an address: the page's
 * address (and its `#` part, which on the League page holds the league number and the
 * username) is never read here. The same list is in
 * `backend/src/ontheclock/problems/names.py`; `tests/problem-from.test.ts` compares the
 * two, and a League tab added to `league/tabs.ts` fails it until it is listed.
 */

/** The League page's tab ids (league/tabs.ts), plus the "More" list. */
export const LEAGUE_TAB_NAMES = [
  "week",
  "lineup",
  "waivers",
  "trade",
  "standings",
  "odds",
  "power",
  "luck",
  "rivalries",
  "league-history",
  "moves",
  "whatif",
  "regret",
  "week-recap",
  "recap",
  "managers",
  "draft",
  "league-rules",
  "whos-left",
  "dynasty-roster",
  "players",
  "weeks-ahead",
  "nfl-games",
  "defenses",
  "more",
] as const;

export const PROBLEM_FROM = [
  "panel",
  "panel-espn",
  "panel-sleeper",
  "practice",
  "keepers",
  "start",
  "touchdowns",
  "moves",
  "board",
  "league",
  ...LEAGUE_TAB_NAMES.map((tab) => `league-${tab}` as const),
  "scouting",
  "leaders",
  "teams",
  "scoring",
  "corrections",
  "career",
  "dynasty",
  "stats",
  "strategies",
  "roles",
  "handcuffs",
  "recap",
  "rankings",
  "guillotine",
  "trade-check",
  "sunday",
  "host",
  "streamers",
  "how-long-out",
  "trending",
  "try",
  "cheatsheet",
  "rewind",
  "picks",
  "hindsight",
  "season",
  "outlook",
  "rookies",
  "guide",
  "privacy",
  "terms",
  "new",
  "account",
  "extension",
  "extension-settings",
  "problem",
  "front",
  "other",
] as const;

export type ProblemFrom = (typeof PROBLEM_FROM)[number];

// The footer of every page needs only these two, so they live in a module of their own:
// this one (the whole list and the words) is for the report page.
export { fromForPath, problemPath } from "./problem-path";

/** The page's name in words, for the list "Sent with your report". */
const WORDS: Readonly<Record<string, string>> = {
  panel: "Draft panel",
  "panel-espn": "Draft panel on ESPN",
  "panel-sleeper": "Draft panel on Sleeper",
  practice: "Practice",
  keepers: "Keepers",
  start: "Who should I start",
  touchdowns: "Touchdown luck",
  moves: "Who went where",
  board: "Board",
  rookies: "Rookies",
  league: "League",
  scouting: "Scouting",
  leaders: "Best of the week",
  teams: "Teams",
  scoring: "Your scoring",
  corrections: "Score corrections",
  career: "Your career",
  dynasty: "Dynasty trades",
  stats: "How it did",
  strategies: "Strategies",
  handcuffs: "Handcuffs",
  roles: "Playing time",
  recap: "Shared recap",
  rankings: "Rankings",
  guillotine: "Guillotine calculator",
  "trade-check": "Trade check",
  sunday: "Sunday on the TV",
  host: "Host a draft",
  streamers: "Defenses and kickers",
  "how-long-out": "How long out",
  trending: "Trending",
  try: "Try a draft",
  cheatsheet: "Sheet",
  rewind: "Your past draft",
  picks: "Pick the winners",
  hindsight: "Best possible draft",
  outlook: "Game weather",
  guide: "Guide",
  privacy: "Privacy",
  terms: "Terms",
  new: "What's new",
  account: "Account",
  extension: "Extension page",
  "extension-settings": "Extension settings",
  problem: "Report a problem",
  front: "Front page",
  season: "Season cards",
  other: "Other page",
};

/** The League page's name for one of its tabs: what `LeagueApp` writes for its footer
 * (`league-` and the open tab's id, which the page has already checked). */
export function leagueFrom(tab: string): ProblemFrom {
  return problemFrom(`league-${tab}`) === "other" ? "league" : problemFrom(`league-${tab}`);
}

export function isProblemFrom(name: unknown): name is ProblemFrom {
  return typeof name === "string" && (PROBLEM_FROM as readonly string[]).includes(name);
}

/** A name from the list; anything else (a made-up `?from=`) is "other". */
export function problemFrom(name: string | null | undefined): ProblemFrom {
  return isProblemFrom(name) ? name : "other";
}

export function fromWords(name: ProblemFrom): string {
  const known = WORDS[name];
  if (known !== undefined) return known;
  const tab = name.replace(/^league-/, "");
  return `League, ${tab.charAt(0).toUpperCase()}${tab.slice(1)}`;
}

/** Where "back" leads after sending, for the pages that have somewhere to go back to. */
export function backPath(from: ProblemFrom): string | null {
  if (from === "panel" || from === "front") return "/app/";
  if (from.startsWith("league")) return "/app/league/";
  if (["panel-espn", "panel-sleeper", "extension-settings", "other", "problem"].includes(from))
    return null;
  return `/app/${from}/`;
}

export const BROWSER_NAMES = [
  "Chrome",
  "Edge",
  "Firefox",
  "Safari",
  "Opera",
  "Samsung Internet",
  "other",
] as const;
export const SYSTEM_NAMES = [
  "Windows",
  "macOS",
  "Linux",
  "Android",
  "iOS",
  "ChromeOS",
  "other",
] as const;

export interface ClientFacts {
  readonly browser: (typeof BROWSER_NAMES)[number];
  /** The browser's major version, 0 when it can't be told. */
  readonly browserVersion: number;
  readonly system: (typeof SYSTEM_NAMES)[number];
}

function major(userAgent: string, pattern: RegExp): number {
  const found = pattern.exec(userAgent);
  const number = found?.[1] === undefined ? 0 : Number.parseInt(found[1], 10);
  return Number.isFinite(number) && number >= 0 && number <= 9999 ? number : 0;
}

/** The browser's name and version and the system's name, and nothing else from the user
 * agent: the full text is never sent. */
export function clientFacts(userAgent: string): ClientFacts {
  const ua = userAgent;
  let browser: ClientFacts["browser"] = "other";
  let browserVersion = 0;
  if (/Edg(?:e|A|iOS)?\//.test(ua)) {
    browser = "Edge";
    browserVersion = major(ua, /Edg(?:e|A|iOS)?\/(\d+)/);
  } else if (/OPR\/|Opera/.test(ua)) {
    browser = "Opera";
    browserVersion = major(ua, /(?:OPR|Opera)\/(\d+)/);
  } else if (/SamsungBrowser\//.test(ua)) {
    browser = "Samsung Internet";
    browserVersion = major(ua, /SamsungBrowser\/(\d+)/);
  } else if (/Firefox\/|FxiOS\//.test(ua)) {
    browser = "Firefox";
    browserVersion = major(ua, /(?:Firefox|FxiOS)\/(\d+)/);
  } else if (/Chrome\/|CriOS\//.test(ua)) {
    browser = "Chrome";
    browserVersion = major(ua, /(?:Chrome|CriOS)\/(\d+)/);
  } else if (/Safari\//.test(ua) && /Version\//.test(ua)) {
    browser = "Safari";
    browserVersion = major(ua, /Version\/(\d+)/);
  }
  let system: ClientFacts["system"] = "other";
  if (/Windows/.test(ua)) system = "Windows";
  else if (/Android/.test(ua)) system = "Android";
  else if (/iPhone|iPad|iPod/.test(ua)) system = "iOS";
  else if (/CrOS/.test(ua)) system = "ChromeOS";
  else if (/Mac OS X|Macintosh/.test(ua)) system = "macOS";
  else if (/Linux|X11/.test(ua)) system = "Linux";
  return { browser, browserVersion, system };
}

/** "Chrome 143 on Windows". */
export function clientWords(facts: ClientFacts): string {
  const name =
    facts.browserVersion > 0 ? `${facts.browser} ${facts.browserVersion}` : facts.browser;
  return `${name} on ${facts.system}`;
}
