/**
 * The stats page's headline: the draft edge over ALL measured seasons together, with
 * the range for any season, never one good season alone (docs/CLAIMS.md).
 *
 * Every season is first scaled to a full season (17 weeks): a season measured over 13
 * weeks is worth 13/17 of one. The estimate is the seat-weighted mean of those scaled
 * points. Each season's "in any season" range (its player results shared by every draft
 * of the season) is scaled the same way and combined as if the seasons were independent,
 * which is the same rough rule the scoreboard notes use. It is the range of the AVERAGE
 * of these seasons: one season alone can fall well outside it, even below zero. With one
 * season it is that season's own range.
 */
import type { Edge, Seasons } from "../core/api.gen";

/** Weeks in a full fantasy season, the length every season is scaled to. */
export const FULL_SEASON = 17;

/** What a row's points are worth over a full season (a 13-week row counts 17/13 of it). */
const toFull = (row: Edge["rows"][number]): number => FULL_SEASON / Math.max(1, row.weeks);

export interface PooledEdge {
  readonly value: number;
  readonly low: number;
  readonly high: number;
  readonly seasons: readonly string[];
  readonly drafts: number;
  readonly seats: number;
  readonly betterSeat: number;
  readonly firstPlaceAdvice: number;
  readonly firstPlaceManager: number;
}

/** Weighted mean of `pick(row)` over the rows, weights `seats`. */
function mean(rows: Edge["rows"], pick: (row: Edge["rows"][number]) => number): number {
  const seats = rows.reduce((sum, row) => sum + row.seats, 0);
  return rows.reduce((sum, row) => sum + pick(row) * row.seats, 0) / seats;
}

/** Joint result of every edge row, or null when there are none. */
export function pooledEdge(edge: Edge): PooledEdge | null {
  const rows = edge.rows;
  if (rows.length === 0) return null;
  const seats = rows.reduce((sum, row) => sum + row.seats, 0);
  const value = mean(rows, (row) => row.withOdds.value * toFull(row));
  const reach = (side: "low" | "high"): number => {
    const squares = rows.map((row) => {
      const gap = Math.abs(row.withOddsAnySeason[side] - row.withOddsAnySeason.value) * toFull(row);
      return (gap * row.seats) / seats;
    });
    return Math.sqrt(squares.reduce((sum, gap) => sum + gap * gap, 0));
  };
  return {
    value,
    low: value - reach("low"),
    high: value + reach("high"),
    seasons: [...new Set(rows.map((row) => row.season))].toSorted(),
    drafts: rows.reduce((sum, row) => sum + row.drafts, 0),
    seats,
    betterSeat: mean(rows, (row) => row.betterSeat),
    firstPlaceAdvice: mean(rows, (row) => row.firstPlaceAdvice),
    firstPlaceManager: mean(rows, (row) => row.firstPlaceManager),
  };
}

/** "2025", "2025 and 2026", "2025, 2026 and 2027". */
export function seasonList(seasons: readonly string[]): string {
  if (seasons.length <= 1) return seasons[0] ?? "";
  return `${seasons.slice(0, -1).join(", ")} and ${seasons.at(-1)}`;
}

/** The two head-to-head numbers marketing may quote, in ONE place (docs/CLAIMS.md): the
 * seasons' "test part" rows pooled by seats. `titleLift` is titles won relative to the
 * real managers' (0.69 = 69% more), `titles` the plain shares beside it. */
export interface HeadToHead {
  readonly drafts: number;
  readonly playoffs: { readonly advice: number; readonly manager: number };
  readonly titles: { readonly advice: number; readonly manager: number };
  readonly titleLift: number;
}

export function headToHead(seasons: Seasons | null): HeadToHead | null {
  const rows = seasons?.rows.filter((row) => row.scope.startsWith("test part")) ?? [];
  const seats = rows.reduce((sum, row) => sum + row.seats, 0);
  if (seats === 0) return null;
  const share = (pick: (row: (typeof rows)[number]) => number): number =>
    rows.reduce((sum, row) => sum + pick(row) * row.seats, 0) / seats;
  const titles = { advice: share((r) => r.title.advice), manager: share((r) => r.title.manager) };
  return {
    drafts: seats,
    playoffs: {
      advice: share((r) => r.playoffs.advice),
      manager: share((r) => r.playoffs.manager),
    },
    titles,
    titleLift: titles.advice / titles.manager - 1,
  };
}

/** The season whose full-season points are most of the pooled lead, when it is more than
 * half of the sum of the positive leads; else null. Worked out from the rows. */
export function leadingSeason(edge: Edge): string | null {
  const leads = edge.rows.map((row) => ({
    season: row.season,
    lead: Math.max(0, row.withOdds.value * toFull(row)),
  }));
  const total = leads.reduce((sum, row) => sum + row.lead, 0);
  const top = leads.toSorted((a, b) => b.lead - a.lead)[0];
  return top !== undefined && leads.length > 1 && top.lead > total / 2 ? top.season : null;
}
