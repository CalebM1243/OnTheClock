/**
 * A trade on its way to the trade check from another page (the trade chart, #2237): left in
 * storage, taken once.
 */
import type { FoundPlayer } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";

export const CARRY_KEY = "ontheclock.trade.carry.v1";
const MOST = 5;

export interface Sides {
  readonly give: readonly FoundPlayer[];
  readonly get: readonly FoundPlayer[];
}

const NONE: Sides = { give: [], get: [] };

function isPlayer(value: unknown): value is FoundPlayer {
  if (typeof value !== "object" || value === null) return false;
  const p = value as Record<string, unknown>;
  const text = (x: unknown): boolean => x === null || typeof x === "string";
  return (
    typeof p.playerId === "string" && typeof p.name === "string" && text(p.position) && text(p.team)
  );
}

const players = (value: unknown): FoundPlayer[] =>
  Array.isArray(value) ? value.filter(isPlayer).slice(0, MOST) : [];

export function leaveTrade(store: TextStore, sides: Sides): void {
  const bare = (p: FoundPlayer): FoundPlayer => ({
    playerId: p.playerId,
    name: p.name,
    position: p.position,
    team: p.team,
  });
  try {
    store.setItem(
      CARRY_KEY,
      JSON.stringify({ give: sides.give.map(bare), get: sides.get.map(bare) }),
    );
  } catch {
    // Blocked storage: the trade check opens empty.
  }
}

export function takeTrade(store: TextStore): Sides {
  try {
    const kept = store.getItem(CARRY_KEY);
    if (!kept) return NONE;
    store.setItem(CARRY_KEY, "");
    const value = JSON.parse(kept) as { give?: unknown; get?: unknown } | null;
    return { give: players(value?.give), get: players(value?.get) };
  } catch {
    return NONE;
  }
}
