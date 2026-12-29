/** Finding a player by name or position in the panel's lists. Pure: the same name
 * rule as the practice draft's search (`search_form` in
 * `backend/src/ontheclock/practice/drafts.py`), tested on both sides against one table
 * of cases (`tests/fixtures/name-search-cases.json`). It never changes a number or a
 * rank: a filter only chooses which rows are drawn. */
import type { Position } from "./api.gen";
import { bareId } from "./player-id";

const SUFFIXES = new Set(["jr", "sr", "ii", "iii", "iv", "v"]);

/** ``text`` as a name search sees it: lower case, no accents, no periods or
 * apostrophes, hyphens as spaces, and no Jr./Sr./II/III/IV after a first word. */
export function searchForm(text: string): string {
  const plain = text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/\u00df/g, "ss") // what Python's casefold does to ß
    .replace(/-/g, " ")
    .replace(/[.'\u2019`]/g, "");
  const words = plain.split(/\s+/).filter((word) => word !== "");
  // A suffix is dropped only after another word: "V" or "Jr" alone is what was typed.
  return words.filter((word, index) => index === 0 || !SUFFIXES.has(word)).join(" ");
}

/** Whether the search text is part of the name. Nothing typed matches nothing. */
export function nameMatches(needle: string, name: string): boolean {
  const wanted = searchForm(needle);
  return wanted !== "" && searchForm(name).includes(wanted);
}

/** The usual order of positions, for the buttons. */
export const POSITION_ORDER: readonly Position[] = ["QB", "RB", "WR", "TE", "K", "DEF"];

/** What the person typed and tapped: both narrow the list; neither re-ranks it. */
export interface FinderState {
  readonly query: string;
  readonly position: Position | null;
}

export const NO_FINDER: FinderState = { query: "", position: null };

/** Whether any filter is on. */
export function isFinding(state: FinderState): boolean {
  return state.query.trim() !== "" || state.position !== null;
}

/** The positions among ``rows`` (an unlisted one last), in the usual order. */
export function positionsIn(rows: readonly { readonly position: Position | null }[]): Position[] {
  const present = new Set(rows.map((row) => row.position));
  const known = POSITION_ORDER.filter((position) => present.has(position));
  const others = [...present].filter(
    (position): position is Position => position !== null && !POSITION_ORDER.includes(position),
  );
  return [...known, ...others];
}

interface Findable {
  readonly name: string;
  readonly position: Position | null;
}

/** The rows that match the position and the name, in the order given (so a row keeps
 * its true rank, its "vs best" and its chance). */
export function matching<T extends Findable>(rows: readonly T[], state: FinderState): T[] {
  const typed = state.query.trim() !== "";
  return rows.filter(
    (row) =>
      (state.position === null || row.position === state.position) &&
      (!typed || nameMatches(state.query, row.name)),
  );
}

/** A player already taken, from the board: who took him and at which pick. */
export interface GoneHit extends Findable {
  readonly playerId: string;
  /** Our own key for him (`sleeper:<id>`), which the person's tags go by: `playerId` is the
   * draft site's id, and on ESPN that can be another player's number. */
  readonly key?: string;
  /** "Team 7, 6.04". */
  readonly by: string;
}

/** What a name is found as, over the lists the panel has. Only a typed name looks past
 * the rows shown: a position alone just narrows them. */
export interface Found<T extends Findable, E extends Findable> {
  /** Among the options (or the auction's list), in their order. */
  readonly rows: T[];
  /** Not among the options, but in the who-lasts table. */
  readonly elsewhere: E[];
  /** Already drafted. */
  readonly gone: GoneHit[];
  /** Nothing anywhere: "Nobody by that name in our lists". */
  readonly none: boolean;
}

/** An id without the "sleeper:" key prefix some lists carry. */
export function find<T extends Findable, E extends Findable & { readonly playerId: string }>(
  state: FinderState,
  rows: readonly T[],
  extra: readonly E[],
  taken: readonly GoneHit[],
  idOf: (row: T) => string,
): Found<T, E> {
  const hits = matching(rows, state);
  if (state.query.trim() === "") {
    return { rows: hits, elsewhere: [], gone: [], none: hits.length === 0 };
  }
  const listed = new Set(rows.map((row) => bareId(idOf(row))));
  const elsewhere = matching(extra, state).filter((row) => !listed.has(bareId(row.playerId)));
  const gone = matching(taken, state);
  return { rows: hits, elsewhere, gone, none: !hits.length && !elsewhere.length && !gone.length };
}
