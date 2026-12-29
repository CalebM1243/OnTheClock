/** How the draft class page says what the server sends. */
import type { Alike, ClassPlayer, ClassTest } from "../core/api.gen";

export const TESTS: Readonly<Record<string, { readonly name: string; readonly short: string }>> = {
  forty: { name: "40-yard dash", short: "40" },
  bench: { name: "Bench press", short: "Bench" },
  vertical: { name: "Vertical jump", short: "Vertical" },
  broad_jump: { name: "Broad jump", short: "Broad" },
  cone: { name: "Three-cone drill", short: "3-cone" },
  shuttle: { name: "Short shuttle", short: "Shuttle" },
};
export const LOWER: ReadonlySet<string> = new Set(["forty", "cone", "shuttle"]);

export const PLURALS: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "receivers",
  TE: "tight ends",
};

/** Pro Football Reference's club letters, in words. */
const CLUBS: Readonly<Record<string, string>> = {
  ARI: "Cardinals",
  ATL: "Falcons",
  BAL: "Ravens",
  BUF: "Bills",
  CAR: "Panthers",
  CHI: "Bears",
  CIN: "Bengals",
  CLE: "Browns",
  DAL: "Cowboys",
  DEN: "Broncos",
  DET: "Lions",
  GNB: "Packers",
  HOU: "Texans",
  IND: "Colts",
  JAX: "Jaguars",
  KAN: "Chiefs",
  LAC: "Chargers",
  LAR: "Rams",
  LVR: "Raiders",
  MIA: "Dolphins",
  MIN: "Vikings",
  NOR: "Saints",
  NWE: "Patriots",
  NYG: "Giants",
  NYJ: "Jets",
  OAK: "Raiders",
  PHI: "Eagles",
  PIT: "Steelers",
  SDG: "Chargers",
  SEA: "Seahawks",
  SFO: "49ers",
  STL: "Rams",
  TAM: "Buccaneers",
  TEN: "Titans",
  WAS: "Commanders",
};

/** The file's letters where the site's differ: the pictures go by the site's. */
const OURS: Readonly<Record<string, string>> = {
  GNB: "GB",
  KAN: "KC",
  LVR: "LV",
  NWE: "NE",
  NOR: "NO",
  SFO: "SF",
  TAM: "TB",
};
export const clubCode = (code: string | null): string | null =>
  code === null ? null : (OURS[code] ?? code);

/** A club in words; the combine file already writes some in full. */
export const clubName = (code: string): string => CLUBS[code] ?? code;

export const heightWords = (inches: number): string => `${Math.floor(inches / 12)}-${inches % 12}`;

export const sizeWords = (p: Pick<ClassPlayer, "height" | "weight">): string =>
  [p.height === null ? null : heightWords(p.height), p.weight === null ? null : `${p.weight} lb`]
    .filter((part) => part !== null)
    .join(" · ");

export const testWords = (test: ClassTest): string =>
  LOWER.has(test.test) ? test.value.toFixed(2) : String(test.value);

/** "1st", "22nd", "13th". */
export function ordinal(n: number): string {
  const ends = ["th", "st", "nd", "rd"];
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return `${n}${(teen ? undefined : ends[n % 10]) ?? "th"}`;
}

/** "faster than 84% of receivers since 2000". */
export function beaten(test: ClassTest, position: string): string | null {
  if (test.betterThan === null) return null;
  const how = LOWER.has(test.test) ? "quicker" : "better";
  return `${how} than ${test.betterThan}% of ${PLURALS[position] ?? "players"} since 2000`;
}

export function pickedWords(p: {
  readonly round: number | null;
  readonly pick: number | null;
  readonly club: string | null;
}): string {
  if (p.round === null) return "Not drafted";
  const at = p.pick === null ? "" : `, pick ${p.pick}`;
  return `Round ${p.round}${at}${p.club === null ? "" : ` · ${clubName(p.club)}`}`;
}

/** What an earlier player became, good or bad, in counts. */
export function becameWords(a: Alike): string {
  if (a.games === null) return "No NFL games on record";
  const parts = [`${a.games} ${a.games === 1 ? "game" : "games"}`];
  if (a.starts !== null)
    parts.push(`${a.starts} ${a.starts === 1 ? "season" : "seasons"} as a starter`);
  if (a.proBowls !== null && a.proBowls > 0)
    parts.push(`${a.proBowls} Pro ${a.proBowls === 1 ? "Bowl" : "Bowls"}`);
  return parts.join(", ");
}

export const initials = (name: string): string =>
  name
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word.charAt(0))
    .join("")
    .toUpperCase();
