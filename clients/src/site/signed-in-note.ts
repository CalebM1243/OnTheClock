/** This browser's note that the server last said someone is signed in here. It opens nothing:
 * it only lets a page choose, before the server answers, what to show or ask for first. */

/** Set when the server said this browser is signed in, so the next visit goes straight
 * to the draft page and a signed-in person never sees the front page flash by. */
export const SIGNED_IN_NOTE = "ontheclock.front.signedin.v1";

/** Set while the signed-in account is one the browser extension has signed in to, so a
 * page can say at once what is left to do instead of telling its owner to get it. */
export const EXTENSION_NOTE = "ontheclock.front.extension.v1";

/** Keep what the server said of the extension; `false` for nobody signed in too. Never throws. */
export function noteExtension(store: NoteStore, on: boolean): void {
  try {
    if (on) store.setItem(EXTENSION_NOTE, "1");
    else if (store.removeItem !== undefined) store.removeItem(EXTENSION_NOTE);
    else store.setItem(EXTENSION_NOTE, "");
  } catch {
    // Blocked or full storage: the link to the extension shows, as before.
  }
}

/** The short mark (league/choice.ts `seenMark`, never the address) of the account signed in
 * here, for the No signal screen (offline.js), which can't ask the server whose kept lineup
 * it may show. Written only together with the note (`noteSignedIn`), so that one person's
 * mark never stands under another's sign-in. */
export const ACCOUNT_MARK_KEY = "ontheclock.account.mark.v1";

/** Keep the mark, or drop it. Never throws. */
function noteMark(store: NoteStore, mark: string | null): void {
  try {
    if (mark !== null) store.setItem(ACCOUNT_MARK_KEY, mark);
    else if (store.removeItem !== undefined) store.removeItem(ACCOUNT_MARK_KEY);
    else store.setItem(ACCOUNT_MARK_KEY, "");
  } catch {
    // Blocked or full storage: the screen shows no lineup.
  }
}

/** This page is being left to sign in: what the server still says of the one before no longer
 * counts. For as long as the page is loaded; the next one asks anew. */
let leaving = false;

/** Someone is setting off to sign in, perhaps as somebody else: until the server says who,
 * the mark is nobody's. */
export function forgetAccountMark(store: NoteStore): void {
  leaving = true;
  noteMark(store, null);
}

/** Start as a page just loaded (tests). */
export function stay(): void {
  leaving = false;
}

/** The newest change this browser has seen on What's new (whats-new.ts). */
export const SEEN_KEY = "ontheclock.whatsnew.v1";

/** Saved by an earlier visit: this is someone coming back, not a first visit. */
export const EARLIER_VISIT: readonly string[] = [
  "ontheclock.dashboard.v1",
  SIGNED_IN_NOTE,
  "ontheclock.league.v1",
  "ontheclock.league.espn.v1",
  "ontheclock.league.yahoo.v1",
];

/** Left in the note's place when a sign-in ran out, until the person signs in again or
 * signs out (which removes the note), so every page can say what happened. */
const ENDED = "ended";

/** The part of a browser's storage this needs. */
interface NoteStore {
  getItem?(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem?(key: string): void;
}

/** Remember that this browser is signed in, and as whom, or that it no longer is. A caller
 * who can't say whom leaves no mark. Never throws. */
export function noteSignedIn(store: NoteStore, on: boolean, mark: string | null = null): void {
  noteMark(store, on && !leaving ? mark : null);
  try {
    if (on) startsSeen(store);
    if (on) store.setItem(SIGNED_IN_NOTE, "1");
    else if ((store.getItem?.(SIGNED_IN_NOTE) ?? "") !== "") store.setItem(SIGNED_IN_NOTE, ENDED);
    else if (store.removeItem !== undefined) store.removeItem(SIGNED_IN_NOTE);
    else store.setItem(SIGNED_IN_NOTE, "");
  } catch {
    // Blocked or full storage: the front page may show once more, which is harmless.
  }
}

/** Someone signing in, or giving an access key, where nothing was ever saved has no earlier name or look to compare
 * with: what changed up to today counts as seen, so no dot greets them (#1711). */
export function startsSeen(store: NoteStore): void {
  const has = (key: string): boolean => Boolean(store.getItem?.(key));
  if (store.getItem === undefined || has(SEEN_KEY) || EARLIER_VISIT.some(has)) return;
  store.setItem(SEEN_KEY, new Date().toISOString().slice(0, 10));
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
