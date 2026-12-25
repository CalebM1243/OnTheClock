/** This browser's note that the server last said someone is signed in here. It opens nothing:
 * it only lets a page choose, before the server answers, what to show or ask for first. */

/** Set when the server said this browser is signed in, so the next visit goes straight
 * to the draft page and a signed-in person never sees the front page flash by. */
export const SIGNED_IN_NOTE = "ontheclock.front.signedin.v1";

/** Left in the note's place when a sign-in ran out, until the person signs in again or
 * signs out (which removes the note), so every page can say what happened. */
const ENDED = "ended";

/** The part of a browser's storage this needs. */
interface NoteStore {
  getItem?(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

/** Remember that this browser is signed in, or that it no longer is. Never throws. */
export function noteSignedIn(store: NoteStore, on: boolean): void {
  try {
    if (on) store.setItem(SIGNED_IN_NOTE, "1");
    else if ((store.getItem?.(SIGNED_IN_NOTE) ?? "") !== "") store.setItem(SIGNED_IN_NOTE, ENDED);
    else if (store.removeItem !== undefined) store.removeItem(SIGNED_IN_NOTE);
    else store.setItem(SIGNED_IN_NOTE, "");
  } catch {
    // Blocked or full storage: the front page may show once more, which is harmless.
  }
}

/** Whether the server's last word was that someone is signed in here. */
export function wasSignedIn(store: { getItem(key: string): string | null }): boolean {
  const kept = store.getItem(SIGNED_IN_NOTE) ?? "";
  return kept !== "" && kept !== ENDED;
}

/** Whether a sign-in ran out here and nobody has signed in or out since. */
export function ranOut(store: { getItem(key: string): string | null }): boolean {
  return store.getItem(SIGNED_IN_NOTE) === ENDED;
}

/** Signing out or deleting the account: nothing ran out, so nothing is left to say. */
export function forgetSignedIn(store: NoteStore): void {
  try {
    if (store.removeItem !== undefined) store.removeItem(SIGNED_IN_NOTE);
    else store.setItem(SIGNED_IN_NOTE, "");
  } catch {
    // Blocked or full storage: nothing was kept.
  }
}
