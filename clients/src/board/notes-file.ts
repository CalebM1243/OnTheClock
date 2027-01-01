/**
 * A person's own draft notes as a file they can keep: what goes into the file, how a
 * file is read back (every field checked), and what loading it would change. Plain
 * functions, no browser. The file holds only this person's player ids, tags and note
 * text: no account number, key or email.
 */
import type { NoteOut } from "../core/api.gen";
import { MAX_NOTE } from "./load";
import { TAGS, type Tag } from "./model";

export const FILE_KIND = "ontheclock-draft-notes";
export const FILE_VERSION = 1;
/** The server keeps this many notes per account. */
export const MAX_NOTES = 400;
/** 400 notes of 500 four-byte characters, with room for names; anything bigger is not ours. */
export const MAX_FILE_BYTES = 2_000_000;
const PLAYER_ID = /^sleeper:[A-Za-z0-9_]{1,40}$/;

const TOO_BIG_MESSAGE = "This file is too big to be a notes file. Nothing was changed.";
export const TOO_BIG: ParsedFile = { kind: "bad", message: TOO_BIG_MESSAGE };

export interface FileNote {
  readonly playerId: string;
  readonly tag: Tag | null;
  readonly note: string;
  /** Epoch milliseconds the note was last saved; 0: not known. */
  readonly updatedMs: number;
}

export type ParsedFile =
  | {
      readonly kind: "ok";
      readonly notes: readonly FileNote[];
      /** The order of "My list"; absent in a file from before there was one. */
      readonly order?: readonly string[];
    }
  | { readonly kind: "bad"; readonly message: string };

const NOT_OURS = "This isn't a Handcuff notes file. Nothing was changed.";

/** The text to save: the notes and tags, with the player's name when it is known. */
export function notesFileText(
  notes: Iterable<NoteOut>,
  nameOf: (playerId: string) => string | undefined,
  savedAt: Date,
  order: readonly string[] = [],
): string {
  const list = [...notes]
    .filter((n) => n.tag !== null || n.note !== "")
    .sort((a, b) => a.playerId.localeCompare(b.playerId))
    .map((n) => {
      const name = nameOf(n.playerId);
      return {
        playerId: n.playerId,
        ...(name === undefined ? {} : { name }),
        tag: n.tag,
        note: n.note,
        updatedAt: n.updatedAt,
      };
    });
  return JSON.stringify(
    {
      kind: FILE_KIND,
      version: FILE_VERSION,
      savedAt: savedAt.toISOString(),
      notes: list,
      ...(order.length === 0 ? {} : { order }),
    },
    null,
    2,
  );
}

export function notesFileName(savedAt: Date): string {
  return `handcuff-draft-notes-${savedAt.toISOString().slice(0, 10)}.json`;
}

const DAY_MS = 86_400_000;

/** A note's date; 0 when unknown. A date in the future (a wrong clock, or a file made to
 * win) counts as unknown, so it never beats a note saved here. */
function milliseconds(value: unknown, now = Date.now()): number {
  if (typeof value !== "string") return 0;
  const ms = Date.parse(value);
  return Number.isFinite(ms) && ms <= now + DAY_MS ? ms : 0;
}

function entryOf(raw: unknown): FileNote | undefined {
  if (typeof raw !== "object" || raw === null) return undefined;
  const e = raw as Record<string, unknown>;
  if (typeof e.playerId !== "string" || !PLAYER_ID.test(e.playerId)) return undefined;
  if (typeof e.note !== "string" || e.note.length > MAX_NOTE) return undefined;
  const tag = e.tag ?? null;
  if (tag !== null && !(TAGS as readonly unknown[]).includes(tag)) return undefined;
  return {
    playerId: e.playerId,
    tag: tag as Tag | null,
    note: e.note,
    updatedMs: milliseconds(e.updatedAt),
  };
}

/** A file's order, checked; `null` when it is damaged. */
function orderOf(raw: unknown): string[] | null {
  if (raw === undefined) return [];
  if (!Array.isArray(raw) || raw.length > MAX_NOTES || new Set(raw).size !== raw.length)
    return null;
  const ids = raw as unknown[];
  return ids.every((id) => typeof id === "string" && PLAYER_ID.test(id)) ? (ids as string[]) : null;
}

/** The notes and order in a file's text, or the sentence to show. */
function entriesOf(text: string): { notes: unknown[]; order: unknown } | string {
  if (text.length > MAX_FILE_BYTES) return TOO_BIG_MESSAGE;
  let body: unknown;
  try {
    body = JSON.parse(text.replace(/^\uFEFF/, "")); // a BOM, from an editor, is harmless
  } catch {
    return NOT_OURS;
  }
  if (typeof body !== "object" || body === null) return NOT_OURS;
  const file = body as Record<string, unknown>;
  if (file.kind !== FILE_KIND || !Array.isArray(file.notes)) return NOT_OURS;
  if (file.version !== FILE_VERSION)
    return "This notes file is from a different version of Handcuff. Nothing was changed.";
  if (file.notes.length > MAX_NOTES)
    return `This file has more than ${MAX_NOTES} notes, more than one account can hold. Nothing was changed.`;
  return { notes: file.notes as unknown[], order: file.order };
}

/** Read a file's text back. Anything wrong gives one sentence and no notes at all. */
export function parseNotesFile(text: string): ParsedFile {
  const entries = entriesOf(text);
  if (typeof entries === "string") return { kind: "bad", message: entries };
  const order = orderOf(entries.order);
  if (order === null)
    return { kind: "bad", message: "The list order in this file is damaged. Nothing was changed." };
  const seen = new Set<string>();
  const notes: FileNote[] = [];
  for (const [index, raw] of entries.notes.entries()) {
    const entry = entryOf(raw);
    if (entry === undefined || seen.has(entry.playerId))
      return {
        kind: "bad",
        message: `Note ${index + 1} in this file is damaged. Nothing was changed.`,
      };
    seen.add(entry.playerId);
    if (entry.tag !== null || entry.note !== "") notes.push(entry); // empty: nothing to keep
  }
  return order.length === 0 ? { kind: "ok", notes } : { kind: "ok", notes, order };
}

export interface Plan {
  /** Notes the person has not got yet. */
  readonly add: readonly FileNote[];
  /** Notes that differ, where the file's is the newer. */
  readonly change: readonly FileNote[];
  /** Notes that differ where the saved one is newer (or as new): they stay. */
  readonly keep: number;
  /** Notes already the same. */
  readonly same: number;
  /** Set when loading would pass the most notes one account holds. */
  readonly tooMany: boolean;
}

/** What loading `incoming` onto `existing` would do. The newer text wins; a file note
 * with no date never replaces a saved one. */
export function planLoad(
  existing: ReadonlyMap<string, NoteOut>,
  incoming: readonly FileNote[],
): Plan {
  const add: FileNote[] = [];
  const change: FileNote[] = [];
  let keep = 0;
  let same = 0;
  for (const n of incoming) {
    const have = existing.get(n.playerId);
    if (have === undefined) add.push(n);
    else if (have.tag === n.tag && have.note === n.note) same += 1;
    else if (n.updatedMs > milliseconds(have.updatedAt)) change.push(n);
    else keep += 1;
  }
  return { add, change, keep, same, tooMany: existing.size + add.length > MAX_NOTES };
}

/** The order loading a file's would leave: the file's, then anyone placed only here. `null`
 * when that changes nothing. */
export function orderToLoad(
  current: readonly string[],
  file: readonly string[],
): readonly string[] | null {
  if (file.length === 0) return null;
  const next = [...file, ...current.filter((id) => !file.includes(id))];
  return next.join() === current.join() ? null : next;
}

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** What the person is asked to confirm; the empty string when nothing would change. */
export function planText(plan: Plan): string {
  if (plan.tooMany)
    return `Loading this file would pass the ${MAX_NOTES} notes one account can hold. Nothing was changed.`;
  if (plan.add.length + plan.change.length === 0) return "";
  const parts = [`add ${count(plan.add.length, "note", "notes")}`];
  parts.push(`change ${count(plan.change.length, "note", "notes")}`);
  const kept =
    plan.keep > 0
      ? ` ${plan.keep} ${plan.keep === 1 ? "note stays as it is" : "notes stay as they are"}, because yours is newer.`
      : "";
  return `Loading will ${parts.join(" and ")}.${kept}`;
}
