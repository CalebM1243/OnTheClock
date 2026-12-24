/**
 * Who gets the front page: someone with nothing saved in this browser, no draft in the
 * address and no sign-in seen here. Everyone else gets the draft page as it always was.
 * Kept free of imports that load the live-draft code, so a stranger never downloads it.
 */
import { SAVED_LEAGUE_KEYS } from "../../site/saved-league";
import type { TextStore } from "../remembered";

/** Set when the server said this browser is signed in, so the next visit goes straight
 * to the draft page and a signed-in person never sees the front page flash by. */
export const SIGNED_IN_HINT = "ontheclock.front.signedin.v1";

/** The key the draft page keeps its token, draft and teams under (remembered.ts). */
const REMEMBERED_KEY = "ontheclock.dashboard.v1";

function has(store: TextStore, key: string): boolean {
  try {
    return (store.getItem(key) ?? "") !== "";
  } catch {
    return false; // blocked storage has nothing saved
  }
}

/** True when this visit should open on the front page. */
export function isStranger(store: TextStore, search: string): boolean {
  const address = new URLSearchParams(search);
  // A draft, or a league number carried through the sign-in, belongs to the draft page.
  if (["draft", "paste"].some((name) => (address.get(name) ?? "") !== "")) return false;
  if (has(store, REMEMBERED_KEY) || has(store, SIGNED_IN_HINT)) return false;
  return !SAVED_LEAGUE_KEYS.some((key) => has(store, key));
}

/** Remember that this browser is signed in (or forget it). Never throws. */
export function noteSignedIn(
  store: TextStore & { removeItem?(key: string): void },
  on: boolean,
): void {
  try {
    if (on) store.setItem(SIGNED_IN_HINT, "1");
    else if (store.removeItem !== undefined) store.removeItem(SIGNED_IN_HINT);
    else store.setItem(SIGNED_IN_HINT, "");
  } catch {
    // Blocked or full storage: the front page may show once more, which is harmless.
  }
}
