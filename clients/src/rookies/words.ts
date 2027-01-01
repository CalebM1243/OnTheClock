/** What the rookies page says about one player. */
import type { Rookie, RookiesOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export type Order = "rank" | "adp" | "points" | "draft";

export const ORDER_WORDS: Readonly<Record<Order, string>> = {
  rank: "Our rank",
  adp: "Average pick",
  points: "Points",
  draft: "NFL draft",
};

/** "Moved up 4 picks in 7 days", or "" when he hasn't. */
export function movedWords(player: Rookie, days: number | null): string {
  const change = Math.round(player.adpChange ?? 0);
  if (days === null || change === 0) return "";
  const n = Math.abs(change);
  const way = change > 0 ? "earlier" : "later";
  return `Now goes ${n} pick${n === 1 ? "" : "s"} ${way} than ${days} day${days === 1 ? "" : "s"} ago`;
}

/** The same, short enough for four in one row on a phone. */
export const SHORT_WORDS: Readonly<Record<Order, string>> = {
  rank: "Our rank",
  adp: "Avg pick",
  points: "Points",
  draft: "Draft",
};

/** How his average pick moved, short: "▲ 3" is earlier. `null` when it hasn't, or the days
 * aren't known. */
export function movedMark(
  player: Rookie,
  days: number | null,
): { readonly earlier: boolean; readonly picks: number; readonly said: string } | null {
  const change = Math.round(player.adpChange ?? 0);
  if (days === null || change === 0) return null;
  const picks = Math.abs(change);
  const earlier = change > 0;
  const said = `${picks} pick${picks === 1 ? "" : "s"} ${earlier ? "earlier" : "later"}`;
  return { earlier, picks, said };
}

/** "RB1": his place among his club's players at his position. */
export const depthWords = (player: Rookie): string =>
  player.depth === null ? "" : `${player.position}${player.depth}`;

/** "Round 1, 4th", "Undrafted", or "" when neither is known. */
export function draftWords(player: Rookie): string {
  if (player.draftPick === null) return player.undrafted ? "Undrafted" : "";
  const pick = ordinal(player.draftPick);
  return player.draftRound === null ? pick : `Round ${player.draftRound}, ${pick}`;
}

const VALUE: Readonly<Record<Order, (player: Rookie) => number | null>> = {
  rank: (p) => p.valueRank,
  adp: (p) => p.adp,
  points: (p) => p.points,
  draft: (p) => p.draftPick,
};

/** Best first (the most points, else the lowest number), or the other way round when
 * `reversed`. Those without the number stay last both ways; ties keep the rank order. */
export function inOrder(
  players: readonly Rookie[],
  order: Order,
  reversed = false,
): readonly Rookie[] {
  const sign = (order === "points") !== reversed ? -1 : 1;
  const value = VALUE[order];
  return [...players].sort((a, b) => {
    const x = value(a);
    const y = value(b);
    if (x === null || y === null) return Number(x === null) - Number(y === null);
    return sign * (x - y);
  });
}

const day = (iso: string): string =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "long", day: "numeric" });

export function chartWords(list: RookiesOut): string {
  if (list.depthDate === null) return "Depth charts can't be read right now.";
  return `Depth charts are Sleeper's as of ${day(list.depthDate)}. Before August they are guesses.`;
}
