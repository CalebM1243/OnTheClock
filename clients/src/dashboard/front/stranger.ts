/**
 * Who gets the front page: someone with nothing saved in this browser, no draft or
 * pasted league in the address and no sign-in seen here. Everyone else gets the draft page as it always was.
 * Kept free of imports that load the live-draft code, so a stranger never downloads it.
 */
import { SAVED_LEAGUE_KEYS } from "../../site/saved-league";
import { SIGNED_IN_NOTE } from "../../site/signed-in-note";
import type { TextStore } from "../remembered";

export { noteSignedIn, SIGNED_IN_NOTE as SIGNED_IN_HINT } from "../../site/signed-in-note";

/** In the front page's address: the Sleeper name whose league to show at once. */
export const PEEK_PARAM = "peek";

/** The front page's address that shows `user`'s league without an account. */
export const peekHref = (user: string): string =>
  `/app/?${PEEK_PARAM}=${encodeURIComponent(user.trim())}`;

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
  const query = new URLSearchParams(search);
  // `paste`: back from a sign-in that began with a pasted league (app.tsx).
  if ((query.get("draft") ?? "") !== "" || (query.get("paste") ?? "") !== "") return false;
  if (has(store, REMEMBERED_KEY) || has(store, SIGNED_IN_NOTE)) return false;
  // Sent from the League page to see a league without an account (front/Peek.tsx): the name
  // typed there is saved, and must not cost this visitor the front page.
  if ((query.get(PEEK_PARAM) ?? "") !== "") return true;
  return !SAVED_LEAGUE_KEYS.some((key) => has(store, key));
}
