/** My plan for an auction (#3002): dollars and up to four players for each roster spot. The
 * sums are the cheat sheet's (cheatsheet/money-plan.ts). A way to keep count: nothing here
 * is advice, and no advice reads it. */
import type { PlanPlayer, PlanSpot } from "../../core/api.gen";
import { bareId } from "../../core/player-id";
import {
  fitPlan,
  planned,
  seatBought,
  startPlan,
  type Bought,
  type Dollars,
  type Meant,
  type Priced,
  type Spot,
} from "../../cheatsheet/money-plan";
import type { MoneyPlan } from "./use-plan";

/** The most spots the server keeps (api/plan.py). */
const MAX_SPOTS = 80;

export const dollarsIn = (saved: MoneyPlan): Dollars =>
  Object.fromEntries(saved.spots.map((s) => [s.id, s.dollars]));

export function meantBy(saved: MoneyPlan | null): Meant {
  const spots = saved?.spots ?? [];
  return {
    dollars: saved === null ? {} : dollarsIn(saved),
    wanted: new Map(
      spots.map((s) => [s.id, new Set((s.players ?? []).map((p) => bareId(p.playerId)))]),
    ),
  };
}

export const playersOn = (saved: MoneyPlan | null, id: string): readonly PlanPlayer[] =>
  saved?.spots.find((s) => s.id === id)?.players ?? [];

/** Spots of an earlier lineup that still hold a player. */
export const goneSpots = (saved: MoneyPlan | null, spots: readonly Spot[]): readonly PlanSpot[] =>
  (saved?.spots ?? []).filter(
    (s) => (s.players ?? []).length > 0 && !spots.some((spot) => spot.id === s.id),
  );

/** Every other spot that holds him, by name. */
export function alsoOn(
  saved: MoneyPlan | null,
  spots: readonly Spot[],
  id: string,
  playerId: string,
): readonly string[] {
  return spots
    .filter((s) => s.id !== id && playersOn(saved, s.id).some((p) => p.playerId === playerId))
    .map((s) => s.label);
}

export interface Made {
  /** Who is on a spot already, by spot id. */
  readonly held: ReadonlyMap<string, Bought>;
  readonly open: readonly Spot[];
  /** For the open spots. */
  readonly dollars: Dollars;
}

export interface Input {
  readonly spots: readonly Spot[];
  /** What is left to spend. */
  readonly money: number;
  /** Players the person has already, whose price is no longer in `money`. */
  readonly bought: readonly Bought[];
  readonly players: readonly Priced[];
}

export const paidFor = (bought: readonly Bought[]): number =>
  bought.reduce((n, p) => n + p.paid, 0);

/** The plan for the money there is: the saved shares, or the even start when no dollars were
 * chosen yet. `null` when there is not a dollar for every open spot. */
export function madePlan(saved: MoneyPlan | null, at: Input): Made | null {
  const { held, open } = seatBought(at.spots, at.bought, meantBy(saved));
  if (saved?.money === undefined) {
    const dollars = startPlan(open, at.money, at.players, "even");
    return dollars === null ? null : { held, open, dollars };
  }
  if (open.length === 0 || at.money < open.length) return null;
  const whole = { dollars: dollarsIn(saved), money: saved.money };
  const all = fitPlan(at.spots, whole, at.money + paidFor(at.bought));
  // Kept players can cost more than their spots were given: the rest fits what is left.
  return { held, open, dollars: fitPlan(open, { dollars: all, money: at.money }, at.money) };
}

/** The plan to save: `dollars` on the open spots, what was paid on the others. Players stay
 * on their spots, and so do those of a spot the lineup no longer has. */
export function toSave(
  saved: MoneyPlan | null,
  at: Input,
  made: Made,
  dollars: Dollars,
): MoneyPlan {
  const spots = at.spots.map(({ id }) => ({
    id,
    dollars: made.held.get(id)?.paid ?? dollars[id] ?? 1,
    players: playersOn(saved, id),
  }));
  const gone = goneSpots(saved, at.spots).map((s) => ({ ...s, dollars: 0 }));
  return {
    money: at.money + paidFor(at.bought),
    spots: [...spots, ...gone].slice(0, MAX_SPOTS),
  };
}

/** The plan with other players on one spot. One with no dollars chosen stays so. */
export function withPlayers(
  saved: MoneyPlan | null,
  id: string,
  players: readonly PlanPlayer[],
): MoneyPlan {
  const was = saved?.spots ?? [];
  const spot = was.find((s) => s.id === id) ?? { id, dollars: saved?.money === undefined ? 0 : 1 };
  const next = { ...spot, players };
  const spots = was.some((s) => s.id === id)
    ? was.map((s) => (s.id === id ? next : s))
    : [...was, next];
  // Without dollars a spot with nobody on it says nothing.
  const said =
    saved?.money === undefined ? spots.filter((s) => (s.players ?? []).length > 0) : spots;
  return { ...(saved?.money === undefined ? {} : { money: saved.money }), spots: said };
}

/** How much more than `money` the first choices usually go for, with $1 for every spot that
 * has none; 0 when they fit. A player on two spots is paid for once. */
export function firstsOver(
  saved: MoneyPlan | null,
  open: readonly Spot[],
  money: number,
  priceOf: (playerId: string) => number,
): { readonly cost: number; readonly over: number } {
  const seen = new Set<string>();
  let cost = 0;
  let without = 0;
  for (const spot of open) {
    const first = playersOn(saved, spot.id).find((p) => !seen.has(p.playerId));
    if (first === undefined) without += 1;
    else {
      seen.add(first.playerId);
      cost += priceOf(first.playerId);
    }
  }
  return { cost, over: seen.size === 0 ? 0 : Math.max(0, cost + without - money) };
}

export const leftOver = (made: Made, money: number): number =>
  money - planned(made.open, made.dollars);
