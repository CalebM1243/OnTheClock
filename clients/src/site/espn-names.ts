/**
 * The last known name and season of each ESPN league this browser has seen, beside its
 * number (issue #1455). The server drops a league's read after a week; the pages can then
 * still say which league it was, and that this person already has the extension. What the
 * server says always wins over what is kept here. Cleared with the rest of the saved
 * league (saved-league.ts). Names are other people's text: shown as text only.
 */
/** As long as a league name is shown anywhere (`MAX_LEAGUE_NAME` in league/load.ts). */
const MAX_LEAGUE_NAME = 100;

export const ESPN_NAMES_KEY = "ontheclock.league.espn.names.v1";

/** More leagues than anyone is in; the oldest is dropped past it. */
const MOST = 20;

export interface KeptEspnLeague {
  readonly id: string;
  readonly name?: string;
  readonly season?: number;
}

interface NameStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

const ID = /^\d{1,12}$/;

function cleaned(value: unknown): KeptEspnLeague | null {
  if (typeof value !== "object" || value === null) return null;
  const { id, name, season } = value as Record<string, unknown>;
  if (typeof id !== "string" || !ID.test(id)) return null;
  const text = typeof name === "string" ? name.trim().slice(0, MAX_LEAGUE_NAME) : "";
  return {
    id,
    ...(text === "" ? {} : { name: text }),
    ...(typeof season === "number" && Number.isInteger(season) ? { season } : {}),
  };
}

/** Every league kept, the latest first. Never throws. */
export function keptEspnLeagues(store: Pick<NameStore, "getItem">): readonly KeptEspnLeague[] {
  try {
    const raw: unknown = JSON.parse(store.getItem(ESPN_NAMES_KEY) ?? "[]");
    if (!Array.isArray(raw)) return [];
    return raw.map(cleaned).filter((l): l is KeptEspnLeague => l !== null);
  } catch {
    return [];
  }
}

export function keptEspnLeague(
  store: Pick<NameStore, "getItem">,
  id: string | null,
): KeptEspnLeague | null {
  return keptEspnLeagues(store).find((l) => l.id === id) ?? null;
}

/** Keep what was just read; a name or season the read lacks stays as it was. */
export function keepEspnLeagues(store: NameStore, read: readonly KeptEspnLeague[]): void {
  if (read.length === 0) return;
  const was = keptEspnLeagues(store);
  const now = read.map((league) => ({
    ...was.find((l) => l.id === league.id),
    ...cleaned(league),
  }));
  const rest = was.filter((l) => !read.some((r) => r.id === l.id));
  try {
    store.setItem(ESPN_NAMES_KEY, JSON.stringify([...now, ...rest].slice(0, MOST)));
  } catch {
    // A full or blocked store only loses the names.
  }
}
