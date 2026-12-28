/** Numbers for the trades page's leaderboard and charts, worked out from the graded card. */
import type { CardMoveOut, TransactionCard } from "../core/api.gen";

type Side = CardMoveOut["sides"][number];

export interface Series {
  readonly team: number;
  /** Running net points after each week, weeks 1..N (index 0 is week 1). */
  readonly values: readonly number[];
}

/** The week of each trail value: as the server sent them, or (an older server that
 * sent none) one after another from the side's first week. */
export function trailWeeks(side: Side): readonly number[] {
  const trail = side.trail ?? [];
  const sent = side.trailWeeks;
  if (sent !== undefined && sent.length === trail.length) return sent;
  const first = side.firstWeek ?? 1;
  return trail.map((_, i) => first + i);
}

/** The last week any chart point falls on (at least the weeks graded). */
export function lastWeek(card: TransactionCard): number {
  let last = Math.max(1, card.weeksGraded);
  for (const move of card.moves)
    for (const side of move.sides) for (const week of trailWeeks(side)) last = Math.max(last, week);
  return last;
}

/** Each team's running total of points gained from all its moves, week by week (index 0
 * is week 1). A week a side's trail skips keeps that side's last value. */
export function teamSeries(card: TransactionCard): Series[] {
  const weeks = lastWeek(card);
  const totals = new Map<number, number[]>();
  for (const team of card.teams) totals.set(team.team, new Array<number>(weeks).fill(0));
  for (const move of card.moves) {
    // The team totals leave these out too.
    if (halfRated(move)) continue;
    for (const side of move.sides) {
      const row = totals.get(side.team);
      if (row === undefined) continue;
      addSide(row, side);
    }
  }
  // The moves' points come rounded, so a line can end a tenth off the total the page
  // lists for the team: it ends on that total.
  for (const { team, total } of card.teams) {
    const row = totals.get(team) ?? [];
    if (Math.abs((row[weeks - 1] ?? Infinity) - total) < 1) row[weeks - 1] = total;
  }
  return [...totals].map(([team, values]) => ({ team, values }));
}

function addSide(row: number[], side: Side): void {
  const trail = side.trail ?? [];
  const weeks = trailWeeks(side);
  let at = -1;
  for (let w = 1; w <= row.length; w++) {
    while (at + 1 < weeks.length && (weeks[at + 1] ?? Infinity) <= w) at += 1;
    if (at >= 0) row[w - 1] = (row[w - 1] ?? 0) + (trail[at] ?? 0);
  }
}

/** What changed hands in a move besides players. */
type Extras = Pick<CardMoveOut, "picks" | "money">;

/** A trade with draft picks or waiver money in it: the points leave them out, so it has
 * no winner. */
export function hasExtras(move: Extras): boolean {
  return (move.picks ?? 0) > 0 || move.money === true;
}

/** A trade with a player we don't rate beside players we do: no winner, in no total. */
export function halfRated(move: Pick<CardMoveOut, "leftOut">): boolean {
  return (move.leftOut?.length ?? 0) > 0;
}

/** Two sides less than this many points apart so far: neither came out ahead (issue #2467).
 * It doesn't grow with the season, and it changes no grade and no total. */
const EVEN_UNDER = 5;

export function aboutEven(move: Pick<CardMoveOut, "sides" | "swing">): boolean {
  return move.sides.length === 2 && Math.abs(move.swing) < EVEN_UNDER;
}

/** What else changed hands, in words ("" when only players did). */
export function extrasWords(move: Extras): string {
  const picks = move.picks ?? 0;
  const parts = [
    ...(picks > 0 ? [picks === 1 ? "1 draft pick" : `${picks} draft picks`] : []),
    ...(move.money === true ? ["waiver money"] : []),
  ];
  return parts.join(" and ");
}

/** What one team got when it got no player, without the number of picks. */
export function nothingBut(move: Extras): string {
  return extrasWords(move).replace(/^\d+ draft picks?/, "draft picks") || "nothing";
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

/** What each team came out with from trades, and which teams came out behind in one that
 * wasn't about even: only they can be the worst trader. A trade with picks, money or a player
 * we don't rate in it has no winner, so it names no best or worst trader. */
function tradeSums(card: TransactionCard): { net: Map<number, number>; behind: Set<number> } {
  const net = new Map<number, number>();
  const behind = new Set<number>();
  for (const move of card.moves) {
    if (move.kind !== "trade" || hasExtras(move) || halfRated(move)) continue;
    for (const side of move.sides) {
      net.set(side.team, (net.get(side.team) ?? 0) + side.gain);
      if (side.gain < 0 && !aboutEven(move)) behind.add(side.team);
    }
  }
  return { net, behind };
}

export function leaderboard(card: TransactionCard): Leaderboard {
  const traders = card.teams.filter((t) => t.moves > 0);
  const { net, behind } = tradeSums(card);
  const byTrades = traders
    .map((t) => ({ team: t.team, trades: Math.round((net.get(t.team) ?? 0) * 10) / 10 }))
    .sort((a, b) => b.trades - a.trades);
  const best = byTrades[0];
  const worst = byTrades.filter((t) => behind.has(t.team)).pop();
  const pickups = sidesOf(card, "pickup")
    .filter((p) => p.side.gets.length > 0)
    .sort((a, b) => b.side.gain - a.side.gain);
  const trades = card.moves.filter(
    (m) =>
      m.kind === "trade" && !hasExtras(m) && m.unrated !== true && !halfRated(m) && !aboutEven(m),
  );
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
