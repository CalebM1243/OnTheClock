/** Numbers for the trades page's leaderboard and charts, worked out from the graded card. */
import type { CardMoveOut, TransactionCard } from "../core/api.gen";

type Side = CardMoveOut["sides"][number];

export interface Series {
  readonly team: number;
  /** Running net points after each week, weeks 1..N (index 0 is week 1). */
  readonly values: readonly number[];
}

/** Each team's running total of points gained from all its moves, week by week. */
export function teamSeries(card: TransactionCard): Series[] {
  const weeks = Math.max(1, card.weeksGraded);
  const totals = new Map<number, number[]>();
  for (const team of card.teams) totals.set(team.team, new Array<number>(weeks).fill(0));
  for (const move of card.moves) {
    for (const side of move.sides) {
      const row = totals.get(side.team);
      if (row === undefined || side.firstWeek === null || side.firstWeek === undefined) continue;
      const start = side.firstWeek - 1;
      for (let w = Math.max(0, start); w < weeks; w++) {
        const at = w - start;
        const last = (side.trail?.length ?? 0) - 1;
        if (last < 0) break;
        row[w] = (row[w] ?? 0) + (side.trail[Math.min(at, last)] ?? 0);
      }
    }
  }
  return [...totals].map(([team, values]) => ({ team, values }));
}

export interface Highlight {
  readonly move: CardMoveOut;
  readonly side: Side;
}

function sidesOf(card: TransactionCard, kind: "trade" | "pickup"): Highlight[] {
  const out: Highlight[] = [];
  for (const move of card.moves) {
    if ((move.kind === "trade") !== (kind === "trade")) continue;
    for (const side of move.sides) out.push({ move, side });
  }
  return out;
}

export interface Leaderboard {
  readonly bestTrader: { readonly team: number; readonly points: number } | null;
  readonly worstTrader: { readonly team: number; readonly points: number } | null;
  readonly bestPickup: Highlight | null;
  readonly biggestTrade: CardMoveOut | null;
}

export function leaderboard(card: TransactionCard): Leaderboard {
  const traders = card.teams.filter((t) => t.moves > 0);
  const byTrades = [...traders].sort((a, b) => b.trades - a.trades);
  const best = byTrades[0];
  const worst = byTrades[byTrades.length - 1];
  const pickups = sidesOf(card, "pickup").sort((a, b) => b.side.gain - a.side.gain);
  const trades = card.moves.filter((m) => m.kind === "trade");
  const biggest = [...trades].sort((a, b) => Math.abs(b.swing) - Math.abs(a.swing))[0];
  return {
    bestTrader: best && best.trades > 0 ? { team: best.team, points: best.trades } : null,
    worstTrader:
      worst && worst !== best && worst.trades < 0
        ? { team: worst.team, points: worst.trades }
        : null,
    bestPickup: pickups[0] && pickups[0].side.gain > 0 ? pickups[0] : null,
    biggestTrade: biggest ?? null,
  };
}

/** Up to two letters for a player with no picture. */
export function initials(name: string): string {
  const parts = name
    .replace(/[^\p{L}\s]/gu, "")
    .split(/\s+/)
    .filter(Boolean);
  const first = parts[0]?.[0] ?? "?";
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return (first + last).toUpperCase();
}
