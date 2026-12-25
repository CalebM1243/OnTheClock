/**
 * Who gets the front page: someone with nothing saved in this browser, no draft in the
 * address and no sign-in seen here. Everyone else gets the draft page as it always was.
 * Kept free of imports that load the live-draft code, so a stranger never downloads it.
 */
import { SAVED_LEAGUE_KEYS } from "../../site/saved-league";
import { SIGNED_IN_NOTE } from "../../site/signed-in-note";
import type { TextStore } from "../remembered";

export { noteSignedIn, SIGNED_IN_NOTE as SIGNED_IN_HINT } from "../../site/signed-in-note";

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
  if ((new URLSearchParams(search).get("draft") ?? "") !== "") return false;
  if (has(store, REMEMBERED_KEY) || has(store, SIGNED_IN_NOTE)) return false;
  return !SAVED_LEAGUE_KEYS.some((key) => has(store, key));
}
