/**
 * What was typed in search, read as one question or none (issue #3109). Fixed patterns, no
 * AI: the ten or so shapes a fantasy question has. When in doubt it is none, and search
 * lists its results as ever. Who a name may be comes from `find-names.ts`.
 */
import { clubOfDefense, words, type FoundName } from "./find-names";

/** A name as typed, and who it may be: one man, or several to choose from. */
export interface Asked {
  readonly said: string;
  readonly fits: readonly FoundName[];
}

export type FreeSpot = "QB" | "RB" | "WR" | "TE" | "K" | "DEF";

/** What is asked of one player; `all`: only his name was typed. */
export type About = "all" | "game" | "bye" | "health";

export type Question =
  | { readonly kind: "start"; readonly who: readonly Asked[] }
  | { readonly kind: "trade"; readonly give: readonly Asked[]; readonly get: readonly Asked[] }
  | { readonly kind: "drop"; readonly drop: Asked; readonly add: Asked }
  | { readonly kind: "owner"; readonly who: Asked }
  | { readonly kind: "player"; readonly who: Asked; readonly about: About }
  | { readonly kind: "free"; readonly position: FreeSpot }
  | { readonly kind: "game" }
  | { readonly kind: "news"; readonly who: Asked };

export type Find = (typed: string, most?: number) => readonly FoundName[];

const MOST_TO_START = 4;
const MOST_A_SIDE = 5;
/** How many a name is looked for among, and how many of them are offered. */
const LOOKED = 60;
const OFFERED = 6;
/** A shorter piece of a name in a question is one still being typed. */
const LEAST = 3;

const SUFFIX = /^(?:jr|sr|ii|iii|iv|v)$/;
/** Words of a question, which are never the name asked about. */
const NOT_A_NAME = new Set(
  "start sit bench play trade drop add free news bye who what when best my me i you week".split(
    " ",
  ),
);

/** What everyone types for a man whose name doesn't say it. */
const CALLED: Readonly<Record<string, string>> = { cmc: "christian mccaffrey" };

const plain = (typed: string): string =>
  typed
    .toLowerCase()
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[?!.:;]+(?=\s|$)/g, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Those who fit best: the whole name, then the surname, then any whole word of it, then
 * how a name starts. "Chase" is Ja'Marr Chase, not everyone called Chase. */
function closest(typed: readonly string[], found: readonly FoundName[]): readonly FoundName[] {
  const named = found.map((one) => ({
    one,
    his: words(one.name).filter((word) => !SUFFIX.test(word)),
  }));
  const asked = typed.filter((word) => !SUFFIX.test(word));
  const whole = named.filter(({ his }) => asked.every((word) => his.includes(word)));
  const levels = [
    whole.filter(({ his }) => his.join(" ") === asked.join(" ")),
    whole.filter(({ his }) => his.at(-1) === asked.at(-1)),
    whole,
    named,
  ];
  return (levels.find((level) => level.length > 0) ?? []).map(({ one }) => one);
}

function person(text: string, find: Find): Asked | null {
  const written = text
    .trim()
    .replace(/^the (?=\S)/, "")
    .replace(/'s?$/, "");
  const said = CALLED[written] ?? written;
  const typed = words(clubOfDefense(said) ?? said);
  if (typed.length === 0 || typed.some((word) => NOT_A_NAME.has(word))) return null;
  if (typed.join("").length < LEAST) return null;
  const fits = closest(typed, find(said, LOOKED)).slice(0, OFFERED);
  return fits.length === 0 ? null : { said, fits };
}

/** Every name, or null when one is nobody's or one man is named twice. */
function people(parts: readonly string[], find: Find, most: number): readonly Asked[] | null {
  const all = parts.map((part) => person(part, find));
  const found = all.filter((one) => one !== null);
  if (found.length !== all.length || found.length === 0 || found.length > most) return null;
  const sure = found.flatMap(({ fits }) => (fits.length === 1 ? fits.map((f) => f.playerId) : []));
  return new Set(sure).size === sure.length ? found : null;
}

type Reader = (text: string, find: Find) => Question | null;

const POSITIONS: readonly (readonly [RegExp, FreeSpot])[] = [
  [/\b(?:qbs?|quarterbacks?)\b/, "QB"],
  [/\b(?:rbs?|running backs?)\b/, "RB"],
  [/\b(?:wrs?|(?:wide )?receivers?)\b/, "WR"],
  [/\b(?:tes?|tight ends?)\b/, "TE"],
  [/\b(?:ks?|kickers?)\b/, "K"],
  [/(?:\bd\/st\b|\b(?:defs?|dsts?|defen[sc]es?)\b)/, "DEF"],
];
const FREE = /\b(?:free(?: agents?)?|available|waiver wire|waivers?|pick ?ups?)\b/g;
const AROUND_FREE =
  /\b(?:who|whos|who's|what|whats|what's|is|are|the|best|top|good|any|a|on|to|add|left|out there|this week|in my league|right now)\b/g;

const readFree: Reader = (text) => {
  const spot = POSITIONS.find(([word]) => word.test(text));
  if (spot === undefined || text.search(FREE) < 0) return null;
  const rest = text.replace(spot[0], " ").replace(FREE, " ").replace(AROUND_FREE, " ");
  return rest.trim() === "" ? { kind: "free", position: spot[1] } : null;
};

const GAME =
  /^(?:who (?:do|am|are) (?:i|we) (?:play|playing|facing|against|up against)(?: this week)?|who(?:'s| is) my opponent(?: this week)?|(?:(?:what|how)(?:'s| is) )?my (?:score|matchup|game|opponent)(?: this week)?|am i (?:winning|losing)|are we (?:winning|losing))$/;

const readGame: Reader = (text) => (GAME.test(text) ? { kind: "game" } : null);

/** The first pattern that fits, its name read as one person. */
function oneOf(patterns: readonly RegExp[], text: string, find: Find): Asked | null {
  for (const pattern of patterns) {
    const name = pattern.exec(text)?.[1];
    const who = name === undefined ? null : person(name, find);
    if (who !== null) return who;
  }
  return null;
}

const OWNER = [
  /^who(?:'s| has| owns| got| have| rosters| took) (?:got )?(.+)$/,
  /^whose team is (.+) on$/,
  /^(?:is )?(.+?) (?:free|available|taken|owned|rostered|on waivers|a free agent)(?: in my league)?$/,
];

const readOwner: Reader = (text, find) => {
  const who = oneOf(OWNER, text, find);
  return who === null ? null : { kind: "owner", who };
};

const LEAD = "(?:(?:should|do|can|would|could) (?:i|you) )?";
const DROP = new RegExp(
  `^${LEAD}(?:drop|cut) (.+?) (?:for|to add|and add|add|to get|and pick up|to pick up) (.+)$`,
);
const ADD = new RegExp(
  `^${LEAD}(?:add|pick up|claim) (.+?) (?:for|over|and drop|drop|by dropping|and cut) (.+)$`,
);

const readDrop: Reader = (text, find) => {
  const dropped = DROP.exec(text);
  const added = ADD.exec(text);
  const [out, into] = dropped?.slice(1) ?? added?.slice(1).reverse() ?? [];
  if (out === undefined || into === undefined) return null;
  const [drop, add] = people([out, into], find, 2) ?? [];
  return drop === undefined || add === undefined ? null : { kind: "drop", drop, add };
};

const TRADE = new RegExp(
  `^${LEAD}(?:(?:trade|give|give up|swap|deal|offer|send|accept) )?(?:my )?(.+?) (?:for|to get) (.+)$`,
);
const ALSO = /\s*(?:,|&|\+)\s*(?:and\s+)?|\s+(?:and|plus|with)\s+/;

const readTrade: Reader = (text, find) => {
  const [, out, into] = TRADE.exec(text) ?? [];
  if (out === undefined || into === undefined) return null;
  const give = people(out.split(ALSO), find, MOST_A_SIDE);
  const get = people(into.split(ALSO), find, MOST_A_SIDE);
  if (give === null || get === null) return null;
  const everyone = [...give, ...get].map((one) => one.said);
  return people(everyone, find, 2 * MOST_A_SIDE) === null ? null : { kind: "trade", give, get };
};

const START =
  /^(?:who (?:should|do|would|to) (?:i |you )?(?:start|play|sit|bench|flex)|who(?:'s| is) (?:the )?better|(?:should i |do i )?(?:start|play|sit|bench|flex)|better)\b[,\s]*/;
const WHEN = /\s+(?:this week|today|tonight|(?:in|at) (?:my |the )?flex|sunday|on sunday)$/;
const OR = /\s*,\s*(?:or\s+)?|\s+(?:or|vs|versus)\s+/;
const OVER = /\s*,\s*(?:or\s+)?|\s+(?:or|vs|versus|over)\s+/;

const readStart: Reader = (text, find) => {
  const asked = text.replace(START, "").replace(WHEN, "");
  const verb = START.test(text);
  const parts = asked.split(verb ? OVER : OR);
  if (parts.length < 2) {
    const who = verb ? person(asked, find) : null;
    return who === null ? null : { kind: "player", who, about: "all" };
  }
  const who = people(parts, find, MOST_TO_START);
  return who === null ? null : { kind: "start", who };
};

const NEWS = [
  /^(?:(?:any|the|latest|whats the|what's the|what is the) )*(?:news|latest|update|updates) (?:on|about|for) (.+)$/,
  /^what (?:happened to|is up with) (.+)$/,
  /^what's (?:up|going on) with (.+)$/,
  /^(.+?) (?:news|headlines|updates?|latest)$/,
];

const readNews: Reader = (text, find) => {
  const who = oneOf(NEWS, text, find);
  return who === null ? null : { kind: "news", who };
};

const ABOUT: readonly (readonly [About, readonly RegExp[]])[] = [
  [
    "bye",
    [
      /^(?:(?:when|what week) is )?(.+?) bye(?: week)?$/,
      /^when (?:is|does) (.+?) (?:on (?:a )?bye|have (?:a|his) bye)$/,
      /^is (.+?) on (?:a )?bye(?: this week)?$/,
    ],
  ],
  [
    "game",
    [
      /^(?:when|who|what time) (?:does|do|is|are) (.+?) (?:play|playing|kick off)(?: this week| next| today)?$/,
      /^(.+?) (?:next game|game|opponent|matchup|kickoff)$/,
    ],
  ],
  [
    "health",
    [
      /^(?:is|will) (.+?) (?:be )?(?:hurt|injured|out|playing|play|healthy|questionable|doubtful|active|inactive|ok|okay)(?: this week| today| tonight| sunday)?$/,
      /^(?:how is|how's) (.+)$/,
      /^(.+?) (?:injury|injured|hurt|status|injury status)$/,
    ],
  ],
  [
    "all",
    [
      /^how many points (?:will|does|is) (.+?) (?:score|get|projected|projected for)(?: this week)?$/,
      /^(.+?) (?:points|projections?|projected|expected points|score)(?: this week)?$/,
    ],
  ],
];

const readPlayer: Reader = (text, find) => {
  for (const [about, patterns] of ABOUT) {
    const who = oneOf(patterns, text, find);
    if (who !== null) return { kind: "player", who, about };
  }
  // A name alone is a question about him only where it is all of a name and one man's: the
  // results list the others, and a club's name is its page.
  const typed = words(text);
  const who = person(text, find);
  const only = who?.fits.length === 1 ? who.fits[0] : undefined;
  if (who === null || only === undefined || only.position === "DEF") return null;
  const whole = typed.every((word) => words(only.name).includes(word));
  return whole ? { kind: "player", who, about: "all" } : null;
};

/** The order matters: "is tuten free" before "is tuten playing", "drop A for B" before
 * "A for B". */
const READERS: readonly Reader[] = [
  readFree,
  readGame,
  readOwner,
  readDrop,
  readNews,
  readTrade,
  readStart,
  readPlayer,
];

/** The question in what was typed; null when there is none. */
export function readQuestion(typed: string, find: Find): Question | null {
  const text = plain(typed);
  if (text === "") return null;
  for (const read of READERS) {
    const question = read(text, find);
    if (question !== null) return question;
  }
  return null;
}

/** Everyone the question names, in the order they were typed. */
export function namedIn(question: Question): readonly Asked[] {
  if (question.kind === "start") return question.who;
  if (question.kind === "trade") return [...question.give, ...question.get];
  if (question.kind === "drop") return [question.drop, question.add];
  return "who" in question ? [question.who] : [];
}

/** The same for two ways of typing one question. */
export const questionKey = (question: Question): string =>
  JSON.stringify([
    question.kind,
    "give" in question ? question.give.length : 0,
    "about" in question ? question.about : "",
    "position" in question ? question.position : "",
    namedIn(question).map((one) => one.fits.map((man) => man.playerId)),
  ]);
