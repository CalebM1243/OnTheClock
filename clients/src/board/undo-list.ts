/** Taking back what put players on "My list": a paste, or This or that (#2711). */
import { STAR_TAG } from "../core/my-list";
import type { NoteActions } from "./views";

/** What it did, as far as taking it back needs. */
export interface Added {
  readonly starred: readonly string[];
  /** My list's order before it. */
  readonly before: readonly string[];
}

/** Take back the stars it gave, leaving every note's words, and restore the order. Null when
 * that worked, else why it didn't. It may run long after its page part closed, so it reads
 * through the notes as they were then: the reads and saves are the page's own and stay
 * good. */
export async function undoAdded(notes: NoteActions, added: Added): Promise<string | null> {
  const all = await notes.readAll();
  if (all === null) return "Your notes couldn't be read, so nothing was undone. Try again.";
  const back = added.starred.flatMap((playerId) => {
    const note = all.get(playerId);
    return note?.tag === STAR_TAG ? [{ playerId, tag: null, note: note.note }] : [];
  });
  const result = await notes.restore(back);
  if (result.failed !== null) return `Only part of it was undone: ${result.failed} Try again.`;
  notes.listOrder?.set(added.before);
  return null;
}
