/**
 * Signing out, in one place: the Draft page and the account page both end the session at
 * the server and then forget, on this device, the saved league and the remembered key, so
 * the next person who uses the browser starts clean. Both pages leave the same storage.
 */
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { clearSavedLeague } from "./saved-league";
import { forgetSignedIn } from "./signed-in-note";

/** Ask the server to end this browser's session (the cookie is HttpOnly: the page never
 * sees it). Throws when the server can't be reached; callers go on to `forgetOnDevice`. */
export async function endSession(): Promise<void> {
  await fetch("/auth/signout", { method: "POST", credentials: "same-origin" });
}

/** Forget what this browser kept for the person: the saved league, the access key and
 * the note that someone was signed in. */
export function forgetOnDevice(store: TextStore): void {
  clearSavedLeague(store);
  saveRemembered(store, { ...loadRemembered(store), token: "" });
  forgetSignedIn(store);
}

/** End the session, then forget on this device whatever the server said. Never throws. */
export async function signOutHere(
  store: TextStore,
  end: () => Promise<void> = endSession,
): Promise<void> {
  try {
    await end();
  } catch {
    // The server can't be reached: this device still forgets who was signed in.
  } finally {
    forgetOnDevice(store);
  }
}
