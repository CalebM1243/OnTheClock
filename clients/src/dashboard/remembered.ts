/**
 * What the dashboard pages remember in this browser's local storage (the access key,
 * the last draft, the team per draft). Its own module so the stats page can share the
 * key without loading the draft panel.
 */
import { ESPN_FEED_ID } from "../core/ids";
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
  /** Drafts whose team was found by the page (the saved username's seat), not chosen
   * by hand: the page looks again when such a draft is opened. Left out when none. */
  readonly looked?: readonly string[];
  /** The manager held in each remembered column, so the team stays the person's when
   * the draft order changes. Left out when none is known (the next live board fills it). */
  readonly managers?: Readonly<Record<string, string>>;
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
  const slots = rememberedSlots(value.slots);
  const looked = rememberedLooked(value.looked, slots);
  const managers = rememberedManagers(value.managers, slots);
  return {
    token: typeof value.token === "string" && value.token.length <= 512 ? value.token : "",
    draftId: typeof value.draftId === "string" ? followed(value.draftId) : null,
    slots,
    ...(looked.length === 0 ? {} : { looked }),
    ...(Object.keys(managers).length === 0 ? {} : { managers }),
  };
}

/** The managers remembered: only text, and only for drafts that still have a team. */
function rememberedManagers(
  raw: unknown,
  slots: Readonly<Record<string, number>>,
): Record<string, string> {
  const out: Record<string, string> = {};
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return out;
  for (const [draftId, manager] of Object.entries(raw)) {
    if (
      Object.hasOwn(slots, draftId) &&
      typeof manager === "string" &&
      manager.length >= 1 &&
      manager.length <= 100
    ) {
      out[draftId] = manager;
    }
  }
  return out;
}

/** The drafts whose team was found by the page: only ones that still have a team. */
function rememberedLooked(raw: unknown, slots: Readonly<Record<string, number>>): string[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (id): id is string =>
      typeof id === "string" && Object.hasOwn(slots, id) && !id.startsWith("espn-"),
  );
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
  const looked = rememberedLooked(remembered.looked, slots);
  const managers = rememberedManagers(remembered.managers, slots);
  const { looked: _all, managers: _managers, ...rest } = remembered;
  try {
    store.setItem(
      KEY,
      JSON.stringify({
        ...rest,
        slots,
        ...(looked.length === 0 ? {} : { looked }),
        ...(Object.keys(managers).length === 0 ? {} : { managers }),
      }),
    );
  } catch {
    // Private browsing or a full store: the page works, it just forgets.
  }
}
