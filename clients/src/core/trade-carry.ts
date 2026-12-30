/**
 * A trade taken from "Check a trade" to Dynasty values (#3200). The address holds Sleeper's
 * player ids and nothing else; anyone can type one, so only digits are read, at most a
 * page's worth a side. The players' names go by the tab's own store, to name one the
 * dynasty list doesn't have.
 */
export const CARRY_KEY = "ontheclock.dynasty.carry";
/** The most items the dynasty page holds a side (`MAX_ITEMS`). */
const MOST = 12;
const ID = /^\d{1,12}$/;
const PATH = "/app/dynasty/";

export interface Carried {
  readonly give: readonly string[];
  readonly get: readonly string[];
}

export interface Named {
  readonly playerId: string;
  readonly name: string;
}

export interface CarriedNames {
  readonly names: Readonly<Record<string, string>>;
  /** Players who couldn't go in the address at all (a defense has no number). */
  readonly left: readonly string[];
}

/** The link that takes both sides along; a player with no number stays behind. */
export function carryHref(give: readonly Named[], get: readonly Named[]): string {
  const side = (key: string, players: readonly Named[]): string | null => {
    const ids = players.filter((p) => ID.test(p.playerId)).map((p) => p.playerId);
    return ids.length === 0 ? null : `${key}=${ids.slice(0, MOST).join(".")}`;
  };
  const query = [side("give", give), side("get", get)].filter((part) => part !== null).join("&");
  return `${PATH}${query === "" ? "" : `?${query}`}#trade`;
}

/** The sides an address asks for, or `null` when it names no player. */
export function carriedSides(search: string): Carried | null {
  const query = new URLSearchParams(search);
  const side = (key: string): string[] => {
    const ids = (query.get(key) ?? "").split(/[.,]/).filter((id) => ID.test(id));
    return [...new Set(ids)].slice(0, MOST);
  };
  const give = side("give");
  const get = side("get").filter((id) => !give.includes(id));
  return give.length + get.length === 0 ? null : { give, get };
}

type Store = Pick<Storage, "getItem" | "setItem">;

export function keepNames(store: () => Store, players: readonly Named[]): void {
  const names = Object.fromEntries(players.map((p) => [p.playerId, p.name]));
  const left = players.filter((p) => !ID.test(p.playerId)).map((p) => p.name);
  try {
    store().setItem(CARRY_KEY, JSON.stringify({ names, left }));
  } catch {
    // Blocked storage: a player the list lacks is counted, not named.
  }
}

export function keptNames(store: () => Store): CarriedNames {
  try {
    const kept = JSON.parse(store().getItem(CARRY_KEY) ?? "null") as CarriedNames | null;
    if (kept !== null && typeof kept.names === "object" && Array.isArray(kept.left)) return kept;
  } catch {
    // Blocked or damaged: no names.
  }
  return { names: {}, left: [] };
}
