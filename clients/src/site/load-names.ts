/** The names players are found by (issue #2079), kept on the phone for a day. */
import { keyHeaders } from "../core/ask";
import { loadRemembered } from "../dashboard/remembered";
import type { NameRow } from "./find-names";

export const NAMES_KEY = "ontheclock.search.names.v1";
const KEPT_MS = 24 * 60 * 60 * 1000;
const SLOW_MS = 10_000;

export interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

const isRows = (value: unknown): value is readonly NameRow[] =>
  Array.isArray(value) && value.every(Array.isArray);

function kept(store: Store, now: number): readonly NameRow[] | null {
  try {
    const raw = JSON.parse(store.getItem(NAMES_KEY) ?? "null") as {
      at?: unknown;
      players?: unknown;
    } | null;
    if (typeof raw?.at !== "number" || now - raw.at > KEPT_MS) return null;
    return isRows(raw.players) ? raw.players : null;
  } catch {
    return null;
  }
}

/** The list; null when it can't be had, and search goes on without it. */
export async function loadNames(
  store: Store,
  send: typeof fetch = (input, init) => fetch(input, init),
  now: number = Date.now(),
): Promise<readonly NameRow[] | null> {
  const had = kept(store, now);
  if (had !== null) return had;
  try {
    const { token } = loadRemembered(store);
    const answer = await send("/api/v1/nfl/players/names", {
      credentials: "same-origin",
      headers: keyHeaders(location.origin, token),
      signal: AbortSignal.timeout(SLOW_MS),
    });
    if (!answer.ok) return null;
    const { players } = (await answer.json()) as { players?: unknown };
    if (!isRows(players)) return null;
    try {
      store.setItem(NAMES_KEY, JSON.stringify({ at: now, players }));
    } catch {
      // Full storage: it is read again next time.
    }
    return players;
  } catch {
    return null;
  }
}
