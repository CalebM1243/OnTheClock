/** What the rookies page says about one player. */
import type { Rookie, RookiesOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export type Order = "rank" | "adp";

/** "2nd on the depth chart · picked 12th by his club · usually goes 61st, we rank him 48th". */
export function whereWords(player: Rookie): string {
  const parts: string[] = [];
  if (player.depth !== null) parts.push(`${ordinal(player.depth)} on the depth chart`);
  if (player.draftPick !== null) parts.push(`picked ${ordinal(player.draftPick)} by his club`);
  else if (player.undrafted) parts.push("not drafted by a club");
  if (player.adp !== null) parts.push(`usually goes ${ordinal(Math.round(player.adp))}`);
  if (player.valueRank !== null) parts.push(`we rank him ${ordinal(player.valueRank)}`);
  const said = parts.join(" · ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

/** "Moved up 4 picks in 7 days", or "" when he hasn't. */
export function movedWords(player: Rookie, days: number | null): string {
  const change = Math.round(player.adpChange ?? 0);
  if (days === null || change === 0) return "";
  const n = Math.abs(change);
  const way = change > 0 ? "earlier" : "later";
  return `Now goes ${n} pick${n === 1 ? "" : "s"} ${way} than ${days} day${days === 1 ? "" : "s"} ago`;
}

export function pointsWords(player: Rookie): string {
  return player.points === null ? "" : `${Math.round(player.points)} projected points`;
}

/** By our rank as sent, or by average pick with the never-picked last. */
export function inOrder(players: readonly Rookie[], order: Order): readonly Rookie[] {
  if (order === "rank") return players;
  return [...players].sort((a, b) => (a.adp ?? Infinity) - (b.adp ?? Infinity));
}

const day = (iso: string): string =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "long", day: "numeric" });

export function chartWords(list: RookiesOut): string {
  if (list.depthDate === null) return "Depth charts can't be read right now.";
  return `Depth charts are Sleeper's as of ${day(list.depthDate)}. Before August they are guesses.`;
}
