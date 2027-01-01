/**
 * Signing out, in one place: the Draft page and the account page both stop this phone's
 * alerts, end the session at the server and then forget, on this device, the saved league,
 * the practice drafts and everything `ontheclock.dashboard.v1` held (which can include the
 * access key), so the next person who uses the browser starts clean. Both pages leave the
 * same storage.
 */
import { EXTENSION_NOTE } from "./signed-in-note";
import { keyHeaders } from "../core/ask";
import { loadRemembered, REMEMBERED_KEY, type TextStore } from "../dashboard/remembered";
import { dropKeptSheet } from "./drop-sheet";
import { clearSavedLeague } from "./saved-league";
import { CARRY_KEY } from "../core/trade-carry";
import { TRADE_KEY } from "../league/trade-key";
import { PROGRESS_KEY } from "../this-or-that/key";

/** The front page's note that someone here has signed in (`dashboard/front/stranger.ts`).
 * Left behind, the next person on this browser would get the draft page, not the front page. */
export const SIGNED_IN_NOTE = "ontheclock.front.signedin.v1";

/** The longest a sign-out waits for this phone's alerts to be switched off. */
export const PHONE_WAIT_MS = 2000;
/** The part of that wait the server gets, so the browser's own unsubscribe still fits in. */
export const PHONE_CALL_MS = 1200;

/** Ask the server to end this browser's session (the cookie is HttpOnly: the page never
 * sees it). Throws when the server can't be reached or refuses, so no page says "signed
 * out" while the session lives. */
export async function endSession(): Promise<void> {
  const answer = await fetch("/auth/signout", { method: "POST", credentials: "same-origin" });
  if (!answer.ok) throw new Error(`/auth/signout answered ${answer.status}`);
}

/** What a page says when the session is still open at the server. */
export const STILL_SIGNED_IN =
  "Couldn't sign out, so this browser is still signed in. Try again when you're online.";

/** The part of the browser that holds this phone's push subscription. */
export interface PushHolder {
  readonly serviceWorker?: {
    getRegistration(scope: string): Promise<
      | {
          readonly pushManager: {
            getSubscription(): Promise<{
              readonly endpoint: string;
              unsubscribe(): Promise<boolean>;
            } | null>;
          };
        }
      | undefined
    >;
  };
}

/** Switch off this phone's alerts: tell the server to forget it first, then in any case
 * drop the browser's own subscription (so the push service refuses the address even when
 * our call failed). Never throws. */
export async function removeThisPhone(
  token: string,
  holder: PushHolder = navigator,
  send: typeof fetch = (input, init) => fetch(input, init),
): Promise<void> {
  try {
    const registration = await holder.serviceWorker?.getRegistration("/app/");
    const subscription = await registration?.pushManager.getSubscription();
    if (subscription === null || subscription === undefined) return;
    try {
      await send("/api/v1/alerts/devices/remove", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...keyHeaders(location.origin, token),
        },
        body: JSON.stringify({ endpoint: subscription.endpoint }),
        signal: AbortSignal.timeout(PHONE_CALL_MS),
      });
    } catch {
      // The server can't be reached: the browser's own unsubscribe below still helps.
    }
    await subscription.unsubscribe();
  } catch {
    // No service worker, or the browser refused: there is nothing more to switch off here.
  }
}

/** Forget what this browser kept for the person: the saved league, the practice drafts and
 * the whole remembered entry (drafts followed, and the access key it can hold). */
export function forgetOnDevice(store: TextStore): void {
  clearSavedLeague(store);
  const target = store as TextStore & { removeItem?(key: string): void };
  try {
    // The half-made trade is kept for the tab only (league/trade-kept.ts).
    sessionStorage.removeItem(TRADE_KEY);
    sessionStorage.removeItem(CARRY_KEY);
  } catch {
    // Blocked storage, or none: nothing was kept to forget.
  }
  for (const key of [REMEMBERED_KEY, SIGNED_IN_NOTE, EXTENSION_NOTE, PROGRESS_KEY]) {
    try {
      if (target.removeItem === undefined) target.setItem(key, "");
      else target.removeItem(key);
    } catch {
      // Blocked or full storage: nothing was kept to forget.
    }
  }
}

const waited = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

/** Switch off this phone's alerts (waiting at most `PHONE_WAIT_MS`), then end the session
 * whatever happened, then forget on this device. Never throws. False: the server never
 * ended the session, so the caller must not say "signed out". */
export async function signOutHere(
  store: TextStore,
  end: () => Promise<void> = endSession,
  removePhone: (token: string) => Promise<void> = removeThisPhone,
): Promise<boolean> {
  try {
    await Promise.race([removePhone(loadRemembered(store).token), waited(PHONE_WAIT_MS)]);
  } catch {
    // Switching the phone off is best effort: signing out goes on.
  }
  try {
    await end();
    return true;
  } catch {
    // The server can't be reached: this device still forgets what it kept.
    return false;
  } finally {
    forgetOnDevice(store);
    // Waited for, so the page can't move on with the kept cheat sheet still there.
    await dropKeptSheet();
  }
}
