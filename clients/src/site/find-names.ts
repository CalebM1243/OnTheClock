/**
 * Which players fit what was typed in site search (issue #2079). The list comes from
 * `GET /api/v1/nfl/players/names`, most drafted first, and keeps that order here.
 */

/** One row of the server's list: id, name, position, club. */
export type NameRow = readonly (string | null)[];

export interface FoundName {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}

/** How many players search shows. */
export const MOST_NAMES = 6;
/** Fewer letters than this would fit half the league. */
const LEAST = 2;
/** Said after a name, and no part of anyone's initials. */
const SUFFIXES: ReadonlySet<string> = new Set(["jr", "sr", "ii", "iii", "iv", "v"]);

/** A name as its words: no case, accents, dots or apostrophes; a hyphen divides. */
export function words(text: string): readonly string[] {
  return text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[.'\u2018\u2019]/g, "")
    .split(/[^a-z0-9]+/)
    .filter((word) => word !== "");
}

const DEFENSE = /\s+(?:d\/?st|def|defen[sc]e)$/i;

/** "Chiefs D/ST", as ESPN calls a defense, without the last part; null for anything else. */
export function clubOfDefense(typed: string): string | null {
  const text = typed.trim();
  return DEFENSE.test(text) ? text.replace(DEFENSE, "") : null;
}

interface Indexed {
  readonly found: FoundName;
  readonly words: readonly string[];
  /** The name run together ("amon" finds Amon-Ra, and so does "amonra"). */
  readonly whole: string;
  readonly initials: string;
}

function indexed(row: NameRow): Indexed | null {
  const [playerId, name, position = null, team = null] = row;
  if (!playerId || !name) return null;
  const all = words(name);
  return {
    found: { playerId, name, position, team },
    words: all,
    whole: all.join(""),
    initials: all
      .filter((word) => !SUFFIXES.has(word))
      .map((word) => word[0])
      .join(""),
  };
}

/** Every typed word starts a word of his name, each a different one. */
function starts(typed: readonly string[], his: readonly string[]): boolean {
  const left = [...his];
  // The longest first, so "a" doesn't take the word "al" needs.
  return [...typed]
    .sort((a, b) => b.length - a.length)
    .every((word) => {
      const at = left.findIndex((w) => w.startsWith(word));
      if (at < 0) return false;
      left.splice(at, 1);
      return true;
    });
}

function fits(typed: readonly string[], one: Indexed): boolean {
  if (starts(typed, one.words)) return true;
  const run = typed.join("");
  // Initials only whole: "js" is not everyone whose names start with J and S and more.
  return one.whole.startsWith(run) || one.initials === run;
}

/** The list made ready once; `find` then answers each keystroke at once. */
export function nameFinder(rows: readonly NameRow[]) {
  const all = rows.map(indexed).filter((one) => one !== null);
  return function find(typed: string, most = MOST_NAMES): readonly FoundName[] {
    const club = clubOfDefense(typed);
    const asked = words(club ?? typed);
    if (asked.join("").length < LEAST) return [];
    const out: FoundName[] = [];
    for (const one of all) {
      if (out.length >= most) break;
      if (club !== null && one.found.position !== "DEF") continue;
      if (fits(asked, one)) out.push(one.found);
    }
    return out;
  };
}
