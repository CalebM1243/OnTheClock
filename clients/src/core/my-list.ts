/**
 * "My list" in a live draft: the players the person marked for themselves (Target, My
 * bargain, Watch on the prep board, or the star beside a player during the draft), with
 * the chance each is still there, and the ones already taken with who took them.
 *
 * Pure, and only ever a view: a star never reaches the advice, a value or an order. A
 * player marked Avoid is not on the list.
 */
import type { GoneHit } from "./finder";
import { bareId } from "./player-id";
import { tagOf, type PlayerTag, type TagKind } from "./tags";
import type { OddsRow } from "./view";

/** The tags that put a player on the list, in the order the list shows them. */
export const LIST_TAGS: readonly TagKind[] = ["target", "sleeper", "watch"];

/** What the star gives a player who had no tag. */
export const STAR_TAG: TagKind = "target";

type Tags = ReadonlyMap<string, PlayerTag>;

/** The person's list tag on a player, or null when he isn't on the list. */
export function listTag(tags: Tags, playerId: string): TagKind | null {
  const tag = tagOf(tags, playerId)?.tag ?? null;
  return tag !== null && LIST_TAGS.includes(tag) ? tag : null;
}

/** The id a note is saved under (`sleeper:<id>`), or null for a player the notes can't
 * hold: one known only by another site's id, whose number could be someone else's. */
export function noteId(playerId: string): string | null {
  const bare = bareId(playerId);
  return /^[A-Za-z0-9_]{1,40}$/.test(bare) ? `sleeper:${bare}` : null;
}

/** A listed player already drafted. */
export interface ListGone extends GoneHit {
  readonly tag: TagKind;
}

export interface MyList {
  /** Still on the board: the person's own order first, then the table's. */
  readonly here: readonly OddsRow[];
  /** Taken, latest first. */
  readonly gone: readonly ListGone[];
  /** Listed players neither in the table nor taken: too far down for the odds. */
  readonly unseen: number;
  /** Everyone on the list, wherever they are. */
  readonly size: number;
}

export const EMPTY_LIST: MyList = { here: [], gone: [], unseen: 0, size: 0 };

/** The list, from the tags, the who-lasts rows and the picks made. A taken player is told
 * by the key the pick carries (`key`): never by the site's own id, which on ESPN can be
 * another player's number. */
export function myList(tags: Tags, rows: readonly OddsRow[], taken: readonly GoneHit[]): MyList {
  const listed = new Set<string>();
  for (const [id, tag] of tags) {
    if (tag.tag !== null && LIST_TAGS.includes(tag.tag)) listed.add(bareId(id));
  }
  if (listed.size === 0) return EMPTY_LIST;
  const gone: ListGone[] = [];
  const found = new Set<string>();
  for (const hit of taken) {
    const id = hit.key === undefined ? null : bareId(hit.key);
    if (id === null || !listed.has(id) || found.has(id)) continue;
    const tag = listTag(tags, id);
    if (tag === null) continue;
    found.add(id);
    gone.push({ ...hit, tag });
  }
  const here = rows.filter((row) => {
    const id = bareId(row.playerId);
    if (!listed.has(id) || found.has(id)) return false;
    found.add(id);
    return true;
  });
  const place = (row: OddsRow): number => tagOf(tags, row.playerId)?.place ?? listed.size + 400;
  here.sort((a, b) => place(a) - place(b));
  return { here, gone: gone.reverse(), unseen: listed.size - found.size, size: listed.size };
}

/** The chance the list's line shows for a player: to the person's next pick, or on their
 * own turn (when everyone is there now) to the one after. */
export function listChance(row: OddsRow, showNext: boolean): number | null {
  return showNext ? row.next : row.following;
}

/** The players the line on the Advice tab names: the ones most likely to be taken first,
 * since those are the ones to act on. Unknown chances go last. */
export function mostAtRisk(
  here: readonly OddsRow[],
  showNext: boolean,
  count: number,
): readonly OddsRow[] {
  const chance = (row: OddsRow): number => listChance(row, showNext) ?? 2;
  return [...here].sort((a, b) => chance(a) - chance(b)).slice(0, count);
}

/** The tags after the star beside a player was pressed: on puts him on the list (keeping a
 * list tag he has, and his note), off takes the tag away and keeps the note. */
export function starred(tags: Tags, id: string, on: boolean): PlayerTag {
  const was = tagOf(tags, id);
  const kept = was?.tag !== undefined && was.tag !== null && LIST_TAGS.includes(was.tag);
  const tag = on ? (kept ? (was?.tag ?? STAR_TAG) : STAR_TAG) : null;
  return { playerId: id, tag, note: was?.note ?? "" };
}

/** The map with `next` in place of the player's old entry, however that was spelled; an
 * entry with neither tag nor note is dropped, as the server drops it. */
export function withTag(tags: Tags, next: PlayerTag): Tags {
  const out = new Map(tags);
  const bare = bareId(next.playerId);
  out.delete(bare);
  out.delete(`sleeper:${bare}`);
  if (next.tag !== null || next.note !== "") out.set(next.playerId, next);
  return out;
}
