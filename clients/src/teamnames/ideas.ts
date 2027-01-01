/**
 * The names the team names page shows (#2235), made from the list in `names.ts`. No browser
 * globals: the page passes what it read.
 */
import { nameMatches, searchForm } from "../core/finder";
import { PATTERNS, PLAYER_NAMES, THEMES } from "./names";

/** How many names the page shows at once. */
export const SHOWN = 10;

/** The longest team name each site takes, as of December 2026 (from how-to guides, not
 * from the sites themselves). ESPN splits a name in two. */
export const SLEEPER_MAX = 25;
export const ESPN_PART_MAX = 15;

const SUFFIX = /^(jr|sr|ii|iii|iv|v)\.?$/i;
/** Words that belong to the surname after them. */
const PARTICLE = /^(st\.?|van|de|del|der|von|la|le)$/i;

/** "Amon-Ra St. Brown" gives "St. Brown"; "Kenneth Walker III" gives "Walker". */
export function surnameOf(full: string): string {
  const words = full.trim().split(/\s+/);
  while (words.length > 1 && SUFFIX.test(words.at(-1) ?? "")) words.pop();
  let from = words.length - 1;
  while (from > 1 && PARTICLE.test(words[from - 1] ?? "")) from -= 1;
  return words.slice(from).join(" ");
}

export function withName(pattern: string, surname: string): string {
  return pattern.replaceAll("{name}", surname);
}

/** A first name and a last name without suffix or punctuation, to find our own names. */
function key(full: string): string {
  return searchForm(
    full
      .split(/\s+/)
      .filter((word) => !SUFFIX.test(word))
      .join(" "),
  );
}

const OWN = new Map(PLAYER_NAMES.map(([player, names]) => [key(player), names]));

export function ownNames(player: string): readonly string[] {
  return OWN.get(key(player)) ?? [];
}

/** One list from several, taking one from each in turn, without any name twice. */
function inTurn(lists: readonly (readonly string[])[]): string[] {
  const out = new Set<string>();
  const longest = Math.max(0, ...lists.map((list) => list.length));
  for (let i = 0; i < longest; i += 1) {
    for (const list of lists) {
      const name = list[i];
      if (name !== undefined) out.add(name);
    }
  }
  return [...out];
}

/** Every pattern with one surname, starting at a different one for each player, so a list
 * of players doesn't open with the same pattern ten times. */
function patterned(surname: string, start: number): string[] {
  const turned = [...PATTERNS.slice(start % PATTERNS.length), ...PATTERNS];
  return turned.slice(0, PATTERNS.length).map((pattern) => withName(pattern, surname));
}

/** Names for a list of players: our own for those we wrote some for, then the patterns. */
export function namesFor(players: readonly string[]): string[] {
  const seen = new Set<string>();
  const surnames: string[] = [];
  for (const player of players) {
    const surname = surnameOf(player);
    if (surname !== "" && !seen.has(surname)) {
      seen.add(surname);
      surnames.push(surname);
    }
  }
  const own = inTurn(players.map(ownNames));
  const rest = inTurn(surnames.map((surname, i) => patterned(surname, i * 3)));
  return [...new Set([...own, ...rest])];
}

/** Names for what was typed: the players of ours it matches, else the word itself. */
export function namesForTyped(typed: string): string[] {
  const words = typed.trim().replace(/\s+/g, " ");
  if (searchForm(words) === "") return [];
  const known = PLAYER_NAMES.filter(([player]) => nameMatches(words, player)).map(([p]) => p);
  if (known.length > 0) return namesFor(known);
  const surname = surnameOf(words);
  return patterned(surname.charAt(0).toUpperCase() + surname.slice(1), 0);
}

export function themeNames(theme: string): readonly string[] {
  return THEMES.find(([label]) => label === theme)?.[1] ?? [];
}

/** The ten from `from` on, going round to the start after the last. */
export function page(names: readonly string[], from: number): readonly string[] {
  if (names.length <= SHOWN) return names;
  return [...names.slice(from), ...names].slice(0, SHOWN);
}

/** Whether a name fits in ESPN's two boxes, broken at a space. */
function fitsEspn(name: string): boolean {
  if (name.length <= ESPN_PART_MAX) return true;
  return [...name.matchAll(/ /g)].some(
    ({ index }) => index <= ESPN_PART_MAX && name.length - index - 1 <= ESPN_PART_MAX,
  );
}

/** What to say about a name that a site won't take, or `null`. */
export function tooLong(name: string): string | null {
  const sleeper = name.length > SLEEPER_MAX;
  const espn = !fitsEspn(name);
  if (sleeper && espn) return "Too long for Sleeper and ESPN";
  if (sleeper) return "Too long for Sleeper";
  return espn ? "Too long for ESPN" : null;
}
