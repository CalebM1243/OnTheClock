/** This browser's note that the server last said someone is signed in here. It opens nothing:
 * it only lets a page choose, before the server answers, what to show or ask for first. */

/** Set when the server said this browser is signed in, so the next visit goes straight
 * to the draft page and a signed-in person never sees the front page flash by. */
export const SIGNED_IN_NOTE = "ontheclock.front.signedin.v1";

/** The part of a browser's storage this needs. */
interface NoteStore {
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

/** Remember that this browser is signed in (or forget it). Never throws. */
export function noteSignedIn(store: NoteStore, on: boolean): void {
  try {
    if (on) store.setItem(SIGNED_IN_NOTE, "1");
    else if (store.removeItem !== undefined) store.removeItem(SIGNED_IN_NOTE);
    else store.setItem(SIGNED_IN_NOTE, "");
  } catch {
    // Blocked or full storage: the front page may show once more, which is harmless.
  }
}

/** Whether the server's last word was that someone is signed in here. */
export function wasSignedIn(store: { getItem(key: string): string | null }): boolean {
  return (store.getItem(SIGNED_IN_NOTE) ?? "") !== "";
}
