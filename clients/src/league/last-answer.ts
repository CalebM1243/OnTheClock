/**
 * The last good answers of the League pages, kept on this device (issue #1360): shown at once
 * on opening, and when a new read can't be had; and the headlines of the More list
 * (more-facts.ts). Signing out, forgetting the league and
 * deleting the account clear it with the rest of the saved league (site/saved-league.ts).
 * Storage that is blocked, full or damaged is treated as empty, never an error.
 */
import type { TextStore } from "../dashboard/remembered";

export const LAST_ANSWER_KEY = "ontheclock.league.last.v1";
/** Answers kept of each kind ("lineup", "waivers"), newest first. */
export const KEPT_PER_KIND = 3;
/** The longest entry kept, in characters: a whole season's plays near the goal line run past
 * 100,000. */
export const LARGEST_ENTRY = 400_000;
/** All of them together: a browser gives a site about 5 million, shared with the rest. */
export const MOST_KEPT = 1_500_000;

/** Whose answer it is; every field must match to get it back. */
export interface AnswerId {
  /** The kind of answer, such as "lineup". */
  readonly what: string;
  readonly platform: string;
  readonly league: string;
  /** The Sleeper username; `null` on ESPN. */
  readonly username: string | null;
  /** A short mark of the access key or account, so another sign-in never sees it. */
  readonly who: string;
}

export interface LastAnswer<T> {
  readonly body: T;
  readonly savedAt: number;
}

interface Entry extends AnswerId {
  readonly savedAt: number;
  readonly body: unknown;
  /** The league's name, where it was known: the No signal screen titles its card with it. */
  readonly name?: string;
}

function entries(store: TextStore): Entry[] {
  try {
    const all: unknown = JSON.parse(store.getItem(LAST_ANSWER_KEY) ?? "[]");
    return Array.isArray(all)
      ? all.filter((e): e is Entry => typeof e === "object" && e !== null)
      : [];
  } catch {
    return [];
  }
}

const same = (a: AnswerId, b: AnswerId): boolean =>
  a.what === b.what &&
  a.platform === b.platform &&
  a.league === b.league &&
  a.username === b.username &&
  a.who === b.who;

/** The newest first, at most `KEPT_PER_KIND` of each kind. */
function newest(all: readonly Entry[]): Entry[] {
  const counts = new Map<string, number>();
  let size = 0;
  return [...all]
    .sort((a, b) => b.savedAt - a.savedAt)
    .filter((e) => {
      const n = (counts.get(e.what) ?? 0) + 1;
      counts.set(e.what, n);
      if (n > KEPT_PER_KIND) return false;
      size += JSON.stringify(e).length;
      return size <= MOST_KEPT;
    });
}

/** Keeps a good answer (never an error or a "stale" one). One too long is not kept, and
 * the older one for the same league goes with it, so it can't pass for the newest. */
export function keepAnswer(
  store: TextStore,
  id: AnswerId,
  body: unknown,
  now: number,
  name?: string,
): void {
  try {
    const entry: Entry = { ...id, savedAt: now, body, ...(name ? { name } : {}) };
    const rest = entries(store).filter((e) => !same(e, id));
    if (JSON.stringify(entry).length <= LARGEST_ENTRY) rest.push(entry);
    store.setItem(LAST_ANSWER_KEY, JSON.stringify(newest(rest)));
  } catch {
    // Full or blocked storage: the page carries on as before.
  }
}

/** The answer kept for `id`, no older than `maxAgeMs` and of the shape `check` accepts
 * (so one from an older version of the page is dropped); else `null`. */
export function lastAnswer<T>(
  store: TextStore,
  id: AnswerId,
  maxAgeMs: number,
  now: number,
  check: (body: unknown) => body is T,
): LastAnswer<T> | null {
  try {
    const found = entries(store).find((e) => same(e, id));
    if (found === undefined || typeof found.savedAt !== "number") return null;
    const age = now - found.savedAt;
    if (!(age >= 0 && age <= maxAgeMs) || !check(found.body)) return null;
    return { body: found.body, savedAt: found.savedAt };
  } catch {
    return null;
  }
}

/** Drops the answer kept for `id` (its league is gone). */
export function forgetAnswer(store: TextStore, id: AnswerId): void {
  try {
    store.setItem(LAST_ANSWER_KEY, JSON.stringify(entries(store).filter((e) => !same(e, id))));
  } catch {
    // Blocked storage: nothing was kept there to begin with.
  }
}
