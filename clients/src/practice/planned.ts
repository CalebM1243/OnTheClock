/** After a practice auction: what the person's money plan set aside for each kind of spot,
 * beside what they paid for the players who filled those spots (#2119). */
import { seatBought, type Bought, type Spot } from "../cheatsheet/money-plan";
import { loadPlan } from "../cheatsheet/saved-plan";
import type { Position, RosterSlot } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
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

/** The league the plan was made for, as the cheat sheet names it. */
function planKey(settings: PracticeSettings): string {
  if (settings.sleeperLeague) return `sleeper:${settings.sleeperLeague}`;
  if (settings.espnLeague) return `espn:${settings.espnLeague}`;
  return "typed";
}

/** Planned and spent by kind of spot; null when there is no plan for this league. Kept
 * players are in neither: a plan is made for the money left after them. A plan made for
 * other money keeps its shares, as on the cheat sheet. */
export function againstPlan(
  storage: TextStore | undefined,
  settings: PracticeSettings | null,
  budget: number,
  mine: readonly PracticePick[],
): readonly Against[] | null {
  if (settings === null) return null;
  const saved = loadPlan(storage, planKey(settings));
  if (saved === null || saved.money <= 0) return null;
  const spots: Spot[] = Object.keys(saved.dollars).map((id) => ({
    id,
    slot: id.replace(/\d+$/, "") as RosterSlot,
    label: id,
  }));
  const kept = mine.reduce((n, p) => n + (p.kept ? (p.price ?? 0) : 0), 0);
  const scale = (budget - kept) / saved.money;
  const bought: Bought[] = mine
    .filter((p) => !p.kept && p.price !== null)
    .sort((a, b) => (b.price ?? 0) - (a.price ?? 0))
    .map((p, i) => ({
      id: p.playerId ?? String(i),
      name: p.name,
      team: p.nflTeam,
      position: p.position as Position | null,
      paid: p.price ?? 0,
    }));
  const { held } = seatBought(spots, bought);
  const lines = GROUPS.flatMap(([on, slots]) => {
    const of = spots.filter((s) => slots.includes(s.slot));
    if (of.length === 0) return [];
    const planned = of.reduce((n, s) => n + Math.round((saved.dollars[s.id] ?? 1) * scale), 0);
    const spent = of.reduce((n, s) => n + (held.get(s.id)?.paid ?? 0), 0);
    return [{ on, planned, spent }];
  });
  return lines.length === 0 ? null : lines;
}
