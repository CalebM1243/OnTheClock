/**
 * The last players opened on this phone, for site search (issue #2079). Kept in this
 * browser only, never sent, and cleared at sign-out with the saved league.
 */
export const LATELY_KEY = "ontheclock.search.lately.v1";
export const MOST_LATELY = 5;

export interface Opened {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  /** Whose numbers `playerId` is. */
  readonly platform: "sleeper" | "espn" | "yahoo";
}

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

const PLATFORMS: ReadonlySet<unknown> = new Set(["sleeper", "espn", "yahoo"]);
const text = (value: unknown): boolean => value === null || typeof value === "string";

function isOpened(value: unknown): value is Opened {
  if (typeof value !== "object" || value === null) return false;
  const one = value as Record<string, unknown>;
  return (
    typeof one["playerId"] === "string" &&
    typeof one["name"] === "string" &&
    text(one["position"]) &&
    text(one["team"]) &&
    PLATFORMS.has(one["platform"])
  );
}

/** Newest first; nothing where storage is blocked or damaged. */
export function openedLately(store: Store): readonly Opened[] {
  try {
    const raw: unknown = JSON.parse(store.getItem(LATELY_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter(isOpened).slice(0, MOST_LATELY) : [];
  } catch {
    return [];
  }
}

function write(store: Store, list: readonly Opened[]): void {
  try {
    store.setItem(LATELY_KEY, JSON.stringify(list));
  } catch {
    // Blocked or full storage: the list is a convenience.
  }
}

export function rememberOpened(store: Store, one: Opened): void {
  if (one.name === "") return;
  const same = (was: Opened): boolean =>
    was.playerId === one.playerId && was.platform === one.platform;
  const { playerId, name, position, team, platform } = one;
  const rest = openedLately(store).filter((was) => !same(was));
  write(store, [{ playerId, name, position, team, platform }, ...rest].slice(0, MOST_LATELY));
}

export const forgetOpened = (store: Store): void => write(store, []);
