/**
 * Signing out in one window signs out the others: a page left open in another one would
 * still show the league of the person who left, and could write their access key back into
 * the browser with the next thing it saved. Such a page is loaded again, and then opens as
 * it does for anyone signed out.
 */
import { loadRemembered, REMEMBERED_KEY } from "../dashboard/remembered";
import { dropTabLeague, FORGOTTEN_KEY, lastForgotten } from "./saved-league";
import { SIGNED_IN_NOTE, wasSignedIn } from "./signed-in-note";

interface Reads {
  getItem(key: string): string | null;
}

interface Who {
  readonly key: string;
  readonly signedIn: boolean;
}

const whoIn = (store: Reads): Who => ({
  // Only read: `loadRemembered` never writes.
  key: loadRemembered(store as Parameters<typeof loadRemembered>[0]).token,
  signedIn: wasSignedIn(store),
});

/** The person who was here is not here any more (someone who arrived changes nothing). */
const left = (before: Who, now: Who): boolean =>
  (before.key !== "" && now.key !== before.key) || (before.signedIn && !now.signedIn);

const KEYS: readonly (string | null)[] = [REMEMBERED_KEY, SIGNED_IN_NOTE, FORGOTTEN_KEY, null];

/** Calls `reload` when the person leaves in another window. Returns what stops it. */
export function watchLeaving(page: Window, store: Reads, reload: () => void): () => void {
  const opened = lastForgotten(store);
  const again = (): void => {
    dropTabLeague(); // a note from an earlier League page in this tab was theirs too
    reload();
  };
  // Another window's change says what was there before; ours is never told to us.
  const changed = (event: StorageEvent): void => {
    if (!KEYS.includes(event.key)) return;
    const before: Reads = {
      getItem: (key) => (key === event.key ? event.oldValue : store.getItem(key)),
    };
    // As it was right after that change: someone else may have signed in since.
    const after: Reads = {
      getItem: (key) => (key === event.key ? event.newValue : store.getItem(key)),
    };
    const cleared = event.key === null; // everything went at once
    const forgotten = lastForgotten(store) !== opened;
    if (cleared || forgotten || left(whoIn(before), whoIn(after))) again();
  };
  // A page the browser put to sleep is told nothing: compare when it is woken.
  let asleep: Who | null = null;
  const sleeps = (): void => {
    asleep = whoIn(store);
  };
  const wakes = (event: PageTransitionEvent): void => {
    if (!event.persisted || asleep === null) return;
    if (lastForgotten(store) !== opened || left(asleep, whoIn(store))) again();
  };
  page.addEventListener("storage", changed);
  page.addEventListener("pagehide", sleeps);
  page.addEventListener("pageshow", wakes);
  return () => {
    page.removeEventListener("storage", changed);
    page.removeEventListener("pagehide", sleeps);
    page.removeEventListener("pageshow", wakes);
  };
}
