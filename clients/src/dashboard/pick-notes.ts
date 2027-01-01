/**
 * Where you and the advice parted in a draft (issue #2466): the best pick the page showed
 * at each of your turns, beside the pick you made. Kept in this browser only, for as many
 * drafts as draft records; signing out drops them (site/saved-league.ts). Storage that is
 * blocked, full or odd means there are no notes, never an error. pick-note-taker.ts writes
 * them while the draft runs.
 */
import { RECORDS_KEPT } from "./draft-record-store";
import type { TextStore } from "./remembered";

export const PICK_NOTES_KEY = "ontheclock.pick-notes.v1";

export interface NamedPick {
  readonly id: string;
  readonly name: string;
}

export interface PickNote {
  readonly pickNo: number;
  readonly round: number;
  /** The best pick of the final answer on screen. */
  readonly ours: NamedPick;
  /** The card said the first two were a toss-up. */
  readonly tossUp: boolean;
  /** Your pick; absent until it is made. */
  readonly took?: NamedPick;
  /** How many picks after yours our player was taken; absent while nobody has him. */
  readonly went?: number;
}

export interface DraftNotes {
  readonly draftId: string;
  /** Picks you have made, keepers aside: what the notes are counted out of. */
  readonly made: number;
  readonly picks: readonly PickNote[];
}

const isNamed = (value: unknown): boolean => {
  const pick = value as Partial<NamedPick> | null;
  return typeof pick?.id === "string" && typeof pick.name === "string";
};

function isNote(value: unknown): value is PickNote {
  const note = value as Partial<PickNote> | null;
  return (
    Number.isInteger(note?.pickNo) &&
    Number.isInteger(note?.round) &&
    isNamed(note?.ours) &&
    (note?.took === undefined || isNamed(note.took))
  );
}

function isDraft(value: unknown): value is DraftNotes {
  const draft = value as Partial<DraftNotes> | null;
  return (
    typeof draft?.draftId === "string" &&
    Number.isInteger(draft.made) &&
    Array.isArray(draft.picks) &&
    draft.picks.every(isNote)
  );
}

function readAll(store: TextStore): DraftNotes[] {
  try {
    const parsed: unknown = JSON.parse(store.getItem(PICK_NOTES_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter(isDraft) : [];
  } catch {
    return [];
  }
}

export function loadPickNotes(store: TextStore, draftId: string): DraftNotes | null {
  return readAll(store).find((draft) => draft.draftId === draftId) ?? null;
}

export function savePickNotes(store: TextStore, notes: DraftNotes): void {
  const others = readAll(store).filter((draft) => draft.draftId !== notes.draftId);
  const next = JSON.stringify([...others, notes].slice(-RECORDS_KEPT));
  try {
    if (store.getItem(PICK_NOTES_KEY) !== next) store.setItem(PICK_NOTES_KEY, next);
  } catch {
    // Blocked or full storage: the report has no "Your picks and ours".
  }
}

/** This browser's storage, or nothing where reading it is refused. */
export function pickNoteStore(): TextStore | null {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}
