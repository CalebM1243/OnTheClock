/** The order of a position's players. */
import type { ClassPlayer } from "../core/api.gen";
import { LOWER, TESTS } from "./words";

/** "picked", "club", "name", "weight" or a test's key. */
export type Order = string;

export const ORDERS: readonly (readonly [Order, string])[] = [
  ["picked", "Draft pick"],
  ["club", "Club"],
  ["name", "Name"],
  ["weight", "Weight"],
  ...Object.entries(TESTS).map(([key, t]) => [key, t.name] as const),
];

const LAST = Number.MAX_SAFE_INTEGER;

/** What a player is sorted by, smallest first; who did not do it comes last. */
function key(player: ClassPlayer, order: Order): number {
  if (order === "picked") return player.pick ?? LAST;
  if (order === "weight") return player.weight === null ? LAST : -player.weight;
  const test = player.tests.find((t) => t.test === order);
  if (test === undefined) return LAST;
  return LOWER.has(order) ? test.value : -test.value;
}

const byName = (a: ClassPlayer, b: ClassPlayer): number => a.name.localeCompare(b.name);

/** The players in groups of `[club, players]`: one group named "" unless ordered by club. */
export function arranged(
  players: readonly ClassPlayer[],
  order: Order,
): readonly (readonly [string, readonly ClassPlayer[]])[] {
  if (order === "name") return [["", [...players].sort(byName)]];
  if (order === "club") {
    const clubs = new Map<string, ClassPlayer[]>();
    for (const player of [...players].sort((a, b) => key(a, "picked") - key(b, "picked"))) {
      const club = player.club ?? "";
      clubs.set(club, [...(clubs.get(club) ?? []), player]);
    }
    // Who has no club comes after the clubs.
    return [...clubs].sort(([a], [b]) => Number(a === "") - Number(b === "") || a.localeCompare(b));
  }
  return [["", [...players].sort((a, b) => key(a, order) - key(b, order) || byName(a, b))]];
}
