/**
 * The person's own list on the cheat sheet (issue #2538): the players they marked Target,
 * My bargain or Watch, in the order they set on the Board; those without a place follow, in
 * the sheet's own order. Pure, and only a view: it goes into no number and no order of the
 * sheet. A player marked Avoid is not on it.
 */
import { bothPoints } from "../calls/calls";
import type { BoardPlayer } from "../core/api.gen";
import { listTag } from "../core/my-list";
import { bareId } from "../core/player-id";
import { tagOf, type PlayerTag } from "../core/tags";
import { keptWord } from "./kept";
import type { Row } from "./sheet";

export interface ListEntry {
  readonly id: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  readonly bye: number | null;
  readonly adp: number | null;
  readonly price: number | null;
  readonly bidUpTo: number | null;
  readonly note: string;
  /** "184 (listed 241)": the person's own call counts in his numbers. */
  readonly called?: string;
  /** "kept" or "your keeper", in a keeper league. */
  readonly kept?: string;
}

export interface Listed {
  readonly entries: readonly ListEntry[];
  /** Listed players neither the sheet nor the board names. */
  readonly unknown: number;
}

export const NOTHING_LISTED: Listed = { entries: [], unknown: 0 };

const NOTE_SHOWN = 60;
/** A list longer than this goes in two columns. */
export const ONE_COLUMN = 15;

/** The bare ids of the listed players. */
export function listedIds(tags: ReadonlyMap<string, PlayerTag>): readonly string[] {
  const ids = new Set<string>();
  for (const id of tags.keys()) if (listTag(tags, id) !== null) ids.add(bareId(id));
  return [...ids];
}

/** A note as printed: one line, cut at 60 characters. */
function short(note: string): string {
  const chars = Array.from(note.replace(/\s+/g, " ").trim());
  return chars.length <= NOTE_SHOWN ? chars.join("") : `${chars.slice(0, NOTE_SHOWN).join("")}…`;
}

/** A player who is not on the sheet, from the board: no price and no average pick, which
 * hang on the sheet's own settings. */
function offSheet(player: BoardPlayer): Row {
  return {
    id: player.playerId,
    name: player.name,
    position: player.position as Row["position"],
    team: player.team,
    value: Number.NEGATIVE_INFINITY,
    points: 0,
    price: null,
    bidUpTo: null,
    adp: null,
    ...(player.bye === null ? {} : { bye: player.bye }),
  };
}

/** Listed players the sheet's rows don't hold, as far as the board names them. */
export function missingRows(
  tags: ReadonlyMap<string, PlayerTag>,
  rows: readonly Row[],
  board: readonly BoardPlayer[],
): readonly Row[] {
  const onSheet = new Set(rows.map((r) => bareId(r.id)));
  const wanted = new Set(listedIds(tags).filter((id) => !onSheet.has(id)));
  return board.filter((p) => wanted.has(bareId(p.playerId))).map(offSheet);
}

/** The list in the order it prints. `rows` are the sheet's and `others` the missing ones. */
export function listOf(
  tags: ReadonlyMap<string, PlayerTag>,
  rows: readonly Row[],
  others: readonly Row[] = [],
): Listed {
  const ids = listedIds(tags);
  if (ids.length === 0) return NOTHING_LISTED;
  const byId = new Map([...others, ...rows].map((r) => [bareId(r.id), r]));
  const found = ids.map((id) => byId.get(id)).filter((r) => r !== undefined);
  const place = (r: Row): number => tagOf(tags, r.id)?.place ?? Number.MAX_SAFE_INTEGER;
  found.sort((a, b) => place(a) - place(b) || (a.value > b.value ? -1 : a.value < b.value ? 1 : 0));
  const entries = found.map((r) => ({
    id: r.id,
    name: r.name,
    position: r.position,
    team: r.team,
    bye: r.bye ?? null,
    adp: r.adp,
    price: r.price,
    bidUpTo: r.bidUpTo,
    note: short(tagOf(tags, r.id)?.note ?? ""),
    ...(r.call === undefined ? {} : { called: bothPoints(r) }),
    ...(r.kept === undefined ? {} : { kept: keptWord(r) }),
  }));
  return { entries, unknown: ids.length - found.length };
}

/** "RB · KC · bye 7 · pick 12.4", with a dash for what isn't known. */
export function entryFacts(entry: ListEntry, auction: boolean, priced: string): string {
  const cost = auction
    ? entry.price === null
      ? "–"
      : priced
    : `pick ${entry.adp === null ? "–" : String(Math.round(entry.adp * 10) / 10)}`;
  return [
    entry.position ?? "–",
    entry.team ?? "–",
    `bye ${entry.bye === null ? "–" : String(entry.bye)}`,
    cost,
    ...(entry.kept === undefined ? [] : [entry.kept]),
    ...(entry.called === undefined ? [] : [`◆ ${entry.called}`]),
  ].join(" · ");
}

export const unknownWords = (n: number): string =>
  n === 1
    ? "1 more player on your list isn't known here."
    : `${n} more players on your list aren't known here.`;
