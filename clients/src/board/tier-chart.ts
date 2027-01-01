/** A position's tiers as a chart (issue #2115): which players are drawn, where each dot and
 * mark stands, and where the biggest drop is. Plain functions: the page draws what these
 * return. */
import type { BoardPlayer } from "../core/api.gen";
import { usualPick } from "./draft-order";
import { tiersOf, type PositionFilter } from "./model";

/** The most players drawn. */
export const CHART_ROWS = 40;

/** Where the lowest and the highest dot stand, in percent of the track. */
const LOW = 3;
const HIGH = 97;

export interface ChartRow {
  readonly player: BoardPlayer;
  /** What the dot stands for: projected points, or value. */
  readonly amount: number;
  /** Where the dot stands, in percent from the left. */
  readonly dot: number;
  /** Where his usual pick (or price) would put him; null without one. */
  readonly mark: number | null;
  /** "pick 31", "$31", "Kept", or nothing. */
  readonly cost: string;
}

export interface ChartTier {
  readonly number: number;
  readonly rows: readonly ChartRow[];
}

export interface Chart {
  readonly tiers: readonly ChartTier[];
  /** "value" where value and points don't rank these players alike. */
  readonly by: "points" | "value";
  /** The widest gap between two players next to each other; null when there is none. */
  readonly drop: { readonly after: BoardPlayer; readonly points: number } | null;
  /** Injured players without a tier. */
  readonly left: number;
  /** Players beyond the first 40. */
  readonly more: number;
}

export interface ChartAbout {
  readonly position: PositionFilter;
  readonly kept: (player: BoardPlayer) => boolean;
  /** In an auction, what he is likely to cost; left out outside one. */
  readonly priceOf?: ((player: BoardPlayer) => number | undefined) | undefined;
}

/** Whether the list's order is also the order of the projected points. */
function pointsAgree(players: readonly BoardPlayer[]): boolean {
  return players.every((p, i) => i === 0 || p.points <= (players[i - 1] as BoardPlayer).points);
}

/** The widest drop, in the numbers as they are written; the first of equal ones. */
export function biggestDrop(
  players: readonly BoardPlayer[],
  of: (player: BoardPlayer) => number,
): Chart["drop"] {
  let found: Chart["drop"] = null;
  for (let i = 1; i < players.length; i += 1) {
    const before = players[i - 1] as BoardPlayer;
    const points = Math.round(of(before)) - Math.round(of(players[i] as BoardPlayer));
    if (points > (found?.points ?? 0)) found = { after: before, points };
  }
  return found;
}

/** What he goes for, earliest or dearest first when sorted from low to high. */
function going(player: BoardPlayer, about: ChartAbout): number | null {
  if (about.kept(player)) return null;
  if (about.priceOf === undefined) return usualPick(player);
  const price = about.priceOf(player);
  return price === undefined ? null : -price;
}

function costText(player: BoardPlayer, about: ChartAbout): string {
  if (about.kept(player)) return "Kept";
  const at = going(player, about);
  if (at === null) return "";
  return at < 0 ? `$${-at}` : `pick ${Math.round(at)}`;
}

/** Each player's mark: the one taken third of these stands where the third best dot is, so a
 * mark left of its dot is a player who goes later than he is worth. */
function marks(
  rows: readonly { readonly player: BoardPlayer; readonly dot: number }[],
  about: ChartAbout,
): ReadonlyMap<BoardPlayer, number> {
  const costed = rows.flatMap((row) => {
    const at = going(row.player, about);
    return at === null ? [] : [{ ...row, at }];
  });
  const taken = [...costed].sort((a, b) => a.at - b.at);
  return new Map(taken.map((row, i) => [row.player, (costed[i] as { dot: number }).dot]));
}

/** The chart of `players`: the list of one position, in its order. */
export function chartOf(players: readonly BoardPlayer[], about: ChartAbout): Chart {
  const tiered = players.filter((p) => p.positionTier > 0);
  const drawn = tiered.slice(0, CHART_ROWS);
  const by = pointsAgree(drawn) ? "points" : "value";
  const of = (p: BoardPlayer): number => (by === "points" ? p.points : p.value);
  const amounts = drawn.map(of);
  const low = Math.min(...amounts);
  const span = Math.max(...amounts) - low;
  const placed = drawn.map((player) => ({
    player,
    dot: span > 0 ? LOW + ((of(player) - low) / span) * (HIGH - LOW) : HIGH,
  }));
  const marked = marks(placed, about);
  const rows = new Map(
    placed.map(({ player, dot }) => [
      player,
      {
        player,
        dot,
        amount: of(player),
        mark: marked.get(player) ?? null,
        cost: costText(player, about),
      },
    ]),
  );
  return {
    tiers: tiersOf(drawn, about.position).map((tier) => ({
      number: tier.number,
      rows: tier.players.map((p) => rows.get(p) as ChartRow),
    })),
    by,
    drop: biggestDrop(drawn, of),
    left: players.length - tiered.length,
    more: tiered.length - drawn.length,
  };
}
