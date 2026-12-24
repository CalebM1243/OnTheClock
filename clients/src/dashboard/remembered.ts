/**
 * What the dashboard pages remember in this browser's local storage (the access key,
 * the last draft, the team per draft). Its own module so the stats page can share the
 * key without loading the draft panel.
 */
import { ESPN_FEED_ID } from "../core/channel";
import { draftIdFromInput } from "../core/sleeper";
import { clearSavedLeague } from "../site/saved-league";

/** A draft worth remembering: a Sleeper draft's number or an ESPN feed id. */
function followed(text: string): string | null {
  return ESPN_FEED_ID.test(text) ? text : draftIdFromInput(text);
}

/** The least of `localStorage` that is used; tests pass their own. */
export interface TextStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface Remembered {
  readonly token: string;
  readonly draftId: string | null;
  readonly slots: Readonly<Record<string, number>>;
}

const KEY = "ontheclock.dashboard.v1";
const MAX_DRAFTS = 50;

/** Read what was remembered. Anything that is not what we wrote is dropped: local
 * storage can hold whatever an earlier version, or anyone at this browser, put there. */
export function loadRemembered(store: TextStore): Remembered {
  const empty: Remembered = { token: "", draftId: null, slots: {} };
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(KEY) ?? "null");
  } catch {
    return empty;
  }
  if (typeof raw !== "object" || raw === null) return empty;
  const value = raw as Record<string, unknown>;
  return {
    token: typeof value.token === "string" && value.token.length <= 512 ? value.token : "",
    draftId: typeof value.draftId === "string" ? followed(value.draftId) : null,
    slots: rememberedSlots(value.slots),
  };
}

/** The team chosen per draft, as remembered: only real draft ids and board columns. */
function rememberedSlots(raw: unknown): Record<string, number> {
  const slots: Record<string, number> = {};
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return slots;
  for (const [draftId, slot] of Object.entries(raw)) {
    if (followed(draftId) === draftId && Number.isInteger(slot) && slot >= 1 && slot <= 64) {
      slots[draftId] = slot as number;
    }
  }
  return slots;
}

export function saveRemembered(store: TextStore, remembered: Remembered): void {
  // A different key than the one saved: whatever league was saved with it goes. Saving no
  // key (a signed-in person) is not a change of person; sign out and delete clear it.
  const before = loadRemembered(store).token;
  if (before !== "" && remembered.token !== "" && before !== remembered.token) {
    clearSavedLeague(store);
  }
  const slots = Object.fromEntries(Object.entries(remembered.slots).slice(-MAX_DRAFTS));
  try {
    store.setItem(KEY, JSON.stringify({ ...remembered, slots }));
  } catch {
    // Private browsing or a full store: the page works, it just forgets.
  }
}
