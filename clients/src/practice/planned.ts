/** After a practice auction: what the person's money plan set aside for each kind of spot,
 * beside what they paid for the players who filled those spots (#2119). */
import { seatBought, type Bought, type Spot } from "../cheatsheet/money-plan";
import { dollarsIn, meantBy } from "../board/plan/money";
import type { MoneyPlan } from "../board/plan/use-plan";
import type { Position, RosterSlot } from "../core/api.gen";
import type { PracticePick, PracticeSettings } from "./load";

const GROUPS: readonly (readonly [string, readonly RosterSlot[]])[] = [
  ["quarterbacks", ["QB"]],
  ["running backs", ["RB"]],
  ["receivers", ["WR"]],
  ["tight ends", ["TE"]],
  ["flex spots", ["WRRB_FLEX", "REC_FLEX", "FLEX"]],
  ["superflex", ["SUPER_FLEX"]],
  ["kickers", ["K"]],
  ["defenses", ["DEF"]],
  ["the bench", ["BN"]],
];

export interface Against {
  readonly on: string;
  readonly planned: number;
  readonly spent: number;
}

/** The league the plan was made for, as the account names it. */
export function planKey(settings: PracticeSettings): string {
  if (settings.sleeperLeague) return `sleeper:${settings.sleeperLeague}`;
  if (settings.espnLeague) return `espn:${settings.espnLeague}`;
  return "none";
}

/** Planned and spent by kind of spot; null when no dollars are planned for this league. A
 * kept player and his spot are in neither: nobody chose that price here. A plan made for
 * other money keeps its shares, as on the cheat sheet. */
export function againstPlan(
  saved: MoneyPlan | null,
  budget: number,
  mine: readonly PracticePick[],
): readonly Against[] | null {
  if (saved?.money === undefined || saved.money <= 0) return null;
  const scale = budget / saved.money;
  const dollars = dollarsIn(saved);
  const spots: Spot[] = Object.keys(dollars).map((id) => ({
    id,
    slot: id.replace(/\d+$/, "") as RosterSlot,
    label: id,
  }));
  const kept = new Set(mine.filter((p) => p.kept).map((p) => p.playerId));
  const bought: Bought[] = mine
    .filter((p) => p.price !== null)
    .sort((a, b) => Number(b.kept) - Number(a.kept) || (b.price ?? 0) - (a.price ?? 0))
    .map((p, i) => ({
      id: p.playerId ?? String(i),
      name: p.name,
      team: p.nflTeam,
      position: p.position as Position | null,
      paid: p.price ?? 0,
    }));
  const { held } = seatBought(spots, bought, meantBy(saved));
  const chosen = spots.filter((s) => !kept.has(held.get(s.id)?.id ?? ""));
  const lines = GROUPS.flatMap(([on, slots]) => {
    const of = chosen.filter((s) => slots.includes(s.slot));
    if (of.length === 0) return [];
    const planned = of.reduce((n, s) => n + Math.round((dollars[s.id] ?? 1) * scale), 0);
    const spent = of.reduce((n, s) => n + (held.get(s.id)?.paid ?? 0), 0);
    return [{ on, planned, spent }];
  });
  return lines.length === 0 ? null : lines;
}
