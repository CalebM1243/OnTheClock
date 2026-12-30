/** The sides an address brought (#3200), as the values know them. */
import type { DynastyValuedPlayer } from "../core/api.gen";
import { type Carried, type CarriedNames } from "../core/trade-carry";
import { listed } from "./listed";

export interface Filled {
  readonly give: readonly DynastyValuedPlayer[];
  readonly get: readonly DynastyValuedPlayer[];
  /** Who was left out, in one line; `null` when everyone came along. */
  readonly missing: string | null;
  /** Both sides came whole: the check can run by itself. */
  readonly whole: boolean;
}

export function fill(
  players: readonly DynastyValuedPlayer[],
  carried: Carried,
  kept: CarriedNames,
): Filled {
  const byId = new Map(players.map((p) => [p.playerId, p]));
  const found = (ids: readonly string[]): DynastyValuedPlayer[] =>
    ids.flatMap((id) => byId.get(id) ?? []);
  const unknown = [...carried.give, ...carried.get].filter((id) => !byId.has(id));
  // Names are only used for the players this address is about.
  const named = unknown.flatMap((id) =>
    Object.hasOwn(kept.names, id) ? (kept.names[id] ?? []) : [],
  );
  const left = kept.left.filter((name) => Object.values(kept.names).includes(name));
  const who = [...named, ...left];
  const others = unknown.length - named.length;
  if (others > 0) who.push(`${others} ${others === 1 ? "player" : "players"}`);
  const give = found(carried.give);
  const get = found(carried.get);
  return {
    give,
    get,
    missing: who.length === 0 ? null : `No value for ${listed(who)}.`,
    whole: who.length === 0 && give.length > 0 && get.length > 0,
  };
}
