/**
 * The head-to-head season replayed with any set of the league's trades undone. The
 * server sends the real games and, for each team-week touched by trades, the points
 * added to the team's score for every combination of undone trades (`cells`), so
 * switching a trade on or off is arithmetic here and never asks the server again.
 * See docs/TRANSACTIONS.md.
 */
import type { WhatIfOut } from "../core/api.gen";

/** Said on the page when the league plays the median. */
export const MEDIAN_NOTE = "This league also plays the weekly median.";

export interface Standing {
  readonly team: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  readonly pointsFor: number;
  /** 1 = first, by wins (a tie counts half) then points scored. */
  readonly rank: number;
  readonly playoffs: boolean;
}

/** `undone[i]` is true when trade `i` is switched off (taken back). */
export type Undone = ReadonlySet<number>;

/** Under half the smallest gap between a score and a median of two-decimal scores. */
const SAME_AS_MEDIAN = 0.001;

function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const half = sorted.length >> 1;
  const upper = sorted[half] ?? 0;
  return sorted.length % 2 === 1 ? upper : ((sorted[half - 1] ?? 0) + upper) / 2;
}

type Table = Map<number, { w: number; l: number; t: number; pf: number }>;

/** Points added to each touched team-week ("team:week") with the `undone` trades taken back. */
function effectsOf(whatif: WhatIfOut, undone: Undone): Map<string, number> {
  const cells = new Map<string, number>();
  for (const cell of whatif.cells) {
    let mask = 0;
    cell.trades.forEach((trade, bit) => {
      if (undone.has(trade)) mask |= 1 << bit;
    });
    // Past five trades in play the rest are added one by one (approximate together).
    let extra = 0;
    cell.extraTrades.forEach((trade, i) => {
      if (undone.has(trade)) extra += cell.extraEffects[i] ?? 0;
    });
    cells.set(`${cell.team}:${cell.week}`, (cell.effects[mask] ?? 0) + extra);
  }
  return cells;
}

/** The second result of a median league, from the changed scores, so that taking back a
 * trade can move the median and with it a third team's result. */
function medianGames(table: Table, whatif: WhatIfOut, effects: Map<string, number>): void {
  if (!whatif.median) return;
  const { weeks, byes } = whatif.median;
  const entries = [
    ...byes,
    ...whatif.games.flatMap((g) => [
      { week: g.week, team: g.home, score: g.homeScore },
      { week: g.week, team: g.away, score: g.awayScore },
    ]),
  ];
  for (const week of weeks) {
    const scores = entries
      .filter((e) => e.week === week)
      .map((e) => ({
        team: e.team,
        score: e.score + (effects.get(`${e.team}:${week}`) ?? 0),
      }));
    const middle = median(scores.map((e) => e.score));
    for (const { team, score } of scores) {
      const row = table.get(team);
      if (row === undefined) continue;
      if (Math.abs(score - middle) < SAME_AS_MEDIAN) row.t++;
      else if (score > middle) row.w++;
      else row.l++;
    }
  }
}

/** Standings of the regular season with the `undone` trades taken back. */
export function standings(whatif: WhatIfOut, undone: Undone): Standing[] {
  const cells = effectsOf(whatif, undone);
  const table: Table = new Map();
  for (const team of whatif.teams) table.set(team, { w: 0, l: 0, t: 0, pf: 0 });
  for (const game of whatif.games) {
    const home = game.homeScore + (cells.get(`${game.home}:${game.week}`) ?? 0);
    const away = game.awayScore + (cells.get(`${game.away}:${game.week}`) ?? 0);
    const a = table.get(game.home);
    const b = table.get(game.away);
    if (a === undefined || b === undefined) continue;
    a.pf += home;
    b.pf += away;
    if (Math.abs(home - away) < 0.005) {
      a.t++;
      b.t++;
    } else if (home > away) {
      a.w++;
      b.l++;
    } else {
      b.w++;
      a.l++;
    }
  }
  medianGames(table, whatif, cells);
  const ordered = [...table.entries()].sort(
    ([x, p], [y, q]) => q.w + q.t / 2 - (p.w + p.t / 2) || q.pf - p.pf || x - y,
  );
  return ordered.map(([team, row], index) => ({
    team,
    wins: row.w,
    losses: row.l,
    ties: row.t,
    pointsFor: Math.round(row.pf * 10) / 10,
    rank: index + 1,
    playoffs: whatif.playoffTeams !== null && index < whatif.playoffTeams,
  }));
}

export interface TradeImpact {
  /** Teams whose win total differs from the real season when only this trade is taken back. */
  readonly changed: { team: number; wins: number }[];
  /** Teams that make or miss the playoffs only because of this trade: +1 made it with the trade. */
  readonly playoffs: { team: number; madeIt: boolean }[];
}

/** What one trade changed: standings with every trade vs with only this one taken back. */
export function tradeImpact(whatif: WhatIfOut, index: number): TradeImpact {
  const real = standings(whatif, new Set());
  const without = new Map(standings(whatif, new Set([index])).map((s) => [s.team, s]));
  const changed: TradeImpact["changed"] = [];
  const playoffs: TradeImpact["playoffs"] = [];
  for (const row of real) {
    const other = without.get(row.team);
    if (other === undefined) continue;
    const delta = row.wins + row.ties / 2 - (other.wins + other.ties / 2);
    if (delta !== 0) changed.push({ team: row.team, wins: delta });
    if (row.playoffs !== other.playoffs) playoffs.push({ team: row.team, madeIt: row.playoffs });
  }
  return { changed, playoffs };
}

export function record(row: Pick<Standing, "wins" | "losses" | "ties">): string {
  return row.ties > 0 ? `${row.wins}-${row.losses}-${row.ties}` : `${row.wins}-${row.losses}`;
}

/** Whether any team-week had more trades in play than the exact table holds. */
export function hasApproximate(whatif: WhatIfOut): boolean {
  return whatif.cells.some((cell) => cell.extraTrades.length > 0);
}
