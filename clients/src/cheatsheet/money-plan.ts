/**
 * An auction's money, planned spot by spot (#2119): a dollar figure for every spot that adds
 * up to the budget, made from the prices players on this sheet are likely to go for. It is a
 * way to keep count; no plan is measured against another, and nothing here changes the most
 * to bid. Pure functions.
 */
import type { DraftContext, Position, RosterSlot } from "../core/api.gen";
import { bareId } from "../core/player-id";
import type { Row } from "./sheet";

export interface Spot {
  readonly id: string;
  readonly slot: RosterSlot;
  readonly label: string;
}

export interface Priced {
  readonly id: string;
  readonly name: string;
  readonly position: Position | null;
  readonly team: string | null;
  readonly price: number;
  readonly value: number;
}

export type Start = "even" | "stars" | "bench";

export const STARTS: readonly { readonly start: Start; readonly name: string }[] = [
  { start: "even", name: "Even" },
  { start: "stars", name: "Two stars" },
  { start: "bench", name: "Strong bench" },
];

/** Dollars by spot id. */
export type Dollars = Readonly<Record<string, number>>;

/** The spots in the order they are listed, with what each is called. */
const ORDER: readonly (readonly [RosterSlot, string])[] = [
  ["QB", "QB"],
  ["RB", "RB"],
  ["WR", "WR"],
  ["TE", "TE"],
  ["WRRB_FLEX", "WR/RB"],
  ["REC_FLEX", "WR/TE"],
  ["FLEX", "Flex"],
  ["SUPER_FLEX", "Superflex"],
  ["K", "K"],
  ["DEF", "DEF"],
  ["BN", "Bench"],
];

const TAKES: Partial<Record<RosterSlot, readonly Position[]>> = {
  WRRB_FLEX: ["RB", "WR"],
  REC_FLEX: ["WR", "TE"],
  FLEX: ["RB", "WR", "TE"],
  SUPER_FLEX: ["QB", "RB", "WR", "TE"],
};

export function fits(slot: RosterSlot, position: Position | null): boolean {
  if (slot === "BN") return position !== null;
  return position !== null && (TAKES[slot] ?? [slot as Position]).includes(position);
}

/** One entry a spot. A league whose lineup names no bench has the rounds left over. */
export const spotsOf = (context: DraftContext): readonly Spot[] =>
  spotsIn(context.roster.slots, context.settings.rounds);

export function spotsIn(
  slots: Readonly<Partial<Record<RosterSlot, number>>>,
  rounds: number,
): readonly Spot[] {
  const starters = ORDER.reduce((n, [slot]) => n + (slot === "BN" ? 0 : (slots[slot] ?? 0)), 0);
  const bench = slots.BN ?? Math.max(0, rounds - starters);
  return ORDER.flatMap(([slot, name]) => {
    const count = slot === "BN" ? bench : (slots[slot] ?? 0);
    return Array.from({ length: count }, (_, i) => ({
      id: `${slot}${i + 1}`,
      slot,
      label: count > 1 ? `${name} ${i + 1}` : name,
    }));
  });
}

/** The sheet's players with a likely price, dearest first. */
export function pricedOf(rows: readonly Row[]): readonly Priced[] {
  return rows
    .flatMap(({ id, name, position, team, price, value }) =>
      price === null ? [] : [{ id, name, position, team, price, value }],
    )
    .sort((a, b) => b.price - a.price || b.value - a.value);
}

/** The first spot of a slot, for the two that "Two stars" spends on. */
function starSpots(spots: readonly Spot[]): ReadonlySet<string> {
  const starters = spots.filter((s) => s.slot !== "BN" && s.slot !== "K" && s.slot !== "DEF");
  const wanted = ["RB1", "WR1", ...starters.map((s) => s.id)];
  const found = wanted.filter((id) => starters.some((s) => s.id === id));
  return new Set([...new Set(found)].slice(0, 2));
}

/** How big a share of the spare money each spot asks for. Kickers and defenses ask for
 * none, so they start at $1; so does the bench, except under "Strong bench". */
function weights(spots: readonly Spot[], start: Start): ReadonlyMap<string, number> {
  const stars = starSpots(spots);
  return new Map(
    spots.map((spot) => {
      if (spot.slot === "K" || spot.slot === "DEF") return [spot.id, 0];
      if (spot.slot === "BN") return [spot.id, start === "bench" ? 2 : 0];
      if (start === "stars") return [spot.id, stars.has(spot.id) ? 6 : 1];
      return [spot.id, start === "bench" ? 5 : 1];
    }),
  );
}

interface Working {
  /** Weighted spots, biggest ask first. */
  readonly spots: readonly Spot[];
  readonly dollars: Record<string, number>;
  readonly picked: Map<string, Priced>;
  readonly players: readonly Priced[];
  /** Money not yet on any spot, above $1 each. */
  spare: number;
}

/** The dearest player for this spot at no more than `most` whom no other spot holds. */
function dearest(work: Working, spot: Spot, most: number): Priced | undefined {
  const held = new Set([...work.picked].filter(([id]) => id !== spot.id).map(([, p]) => p.id));
  return work.players.find(
    (p) => p.price <= most && fits(spot.slot, p.position) && !held.has(p.id),
  );
}

/** Put a real player on a spot: the dearest that fits under `most`. */
function take(work: Working, spot: Spot, most: number): void {
  const player = dearest(work, spot, most);
  if (player === undefined) return;
  const had = work.dollars[spot.id] ?? 1;
  const costs = Math.max(1, Math.round(player.price));
  if (costs < had) return;
  work.picked.set(spot.id, player);
  work.dollars[spot.id] = costs;
  work.spare -= costs - had;
}

/** Move a spot up to the next price it can be paid for, up to `most`; false when there is
 * none. */
function stepUp(work: Working, spot: Spot, most: number): boolean {
  const had = work.dollars[spot.id] ?? 1;
  const held = new Set([...work.picked].filter(([id]) => id !== spot.id).map(([, p]) => p.id));
  // Dearest first, so the last that fits is the next price up.
  const next = work.players
    .filter((p) => fits(spot.slot, p.position) && !held.has(p.id))
    .filter((p) => Math.round(p.price) > had && p.price <= Math.min(had + work.spare, most))
    .at(-1);
  if (next === undefined) return false;
  take(work, spot, next.price);
  return (work.dollars[spot.id] ?? 1) > had;
}

/**
 * A plan for `money` over the open spots. Each weighted spot takes the price of a player
 * who really costs that, so the plan is a team that could be bought; what the prices leave
 * over goes to the spots that asked for money, a dollar at a time. The sum is `money`, and
 * no spot is under $1. Null when there is not $1 for every spot.
 */
export function startPlan(
  spots: readonly Spot[],
  money: number,
  players: readonly Priced[],
  start: Start,
): Dollars | null {
  const total = Math.floor(money);
  if (spots.length === 0 || total < spots.length) return null;
  const asks = weights(spots, start);
  const asking = spots.filter((s) => (asks.get(s.id) ?? 0) > 0);
  // A lineup of nothing but kickers and defenses shares alike.
  const ask = (s: Spot): number => (asking.length > 0 ? (asks.get(s.id) ?? 0) : 1);
  const work: Working = {
    spots: (asking.length > 0 ? asking : [...spots]).sort((a, b) => ask(b) - ask(a)),
    dollars: Object.fromEntries(spots.map((s) => [s.id, 1])),
    picked: new Map(),
    players,
    spare: total - spots.length,
  };
  spend(work, ask);
  return work.dollars;
}

/** Each spot takes a player at its share; what is left goes up a price at a time to the spot
 * furthest under its share, and the last dollars the same way. */
function spend(work: Working, ask: (spot: Spot) => number): void {
  const asked = work.spots.reduce((n, s) => n + ask(s), 0);
  const spare = work.spare;
  for (const spot of work.spots) take(work, spot, 1 + Math.floor((spare * ask(spot)) / asked));
  const has = (s: Spot): number => work.dollars[s.id] ?? 1;
  const under = (): Spot[] => [...work.spots].sort((a, b) => has(a) / ask(a) - has(b) / ask(b));
  for (let moved = true; moved;) {
    // A half over its share at most, so one gap in the prices can't swallow the rest.
    moved = under().some((spot) => stepUp(work, spot, 1 + (1.5 * spare * ask(spot)) / asked));
  }
  while (work.spare > 0) {
    const spot = under()[0] as Spot;
    work.dollars[spot.id] = has(spot) + 1;
    work.spare--;
  }
}

export function planned(spots: readonly Spot[], dollars: Dollars): number {
  return spots.reduce((n, spot) => n + (dollars[spot.id] ?? 1), 0);
}

/** A plan made for `was` dollars, on a league that now has `money` and these spots. Its
 * shares stay; a spot that is gone gives its money back; a new spot starts at $1; and the
 * plan never goes over the money (the dearest spot pays first). */
export function fitPlan(
  spots: readonly Spot[],
  saved: { readonly dollars: Dollars; readonly money: number },
  money: number,
): Dollars {
  const scale = saved.money > 0 ? money / saved.money : 1;
  const out: Record<string, number> = {};
  for (const spot of spots) {
    out[spot.id] = Math.max(1, Math.floor((saved.dollars[spot.id] ?? 1) * scale));
  }
  for (let over = planned(spots, out) - money; over > 0; over--) {
    const top = spots.reduce((a, b) => ((out[b.id] ?? 1) > (out[a.id] ?? 1) ? b : a));
    if ((out[top.id] ?? 1) <= 1) break;
    out[top.id] = (out[top.id] ?? 1) - 1;
  }
  return out;
}

/** What one press of minus or plus moves: $1 at $100, $2 at $200, $10 at $1000. */
export const stepOf = (money: number): number => Math.max(1, Math.round(money / 100));

/** One press on a spot: never under $1, and never past the money. */
export function bump(
  spots: readonly Spot[],
  dollars: Dollars,
  money: number,
  id: string,
  direction: 1 | -1,
): Dollars {
  const had = dollars[id] ?? 1;
  const step = stepOf(money);
  const by =
    direction > 0
      ? Math.min(step, Math.max(0, money - planned(spots, dollars)))
      : -Math.min(step, had - 1);
  return { ...dollars, [id]: had + by };
}

/** Nobody plans a second kicker or defense, so none is named for the bench. */
const worthNaming = (slot: RosterSlot, position: Position | null): boolean =>
  fits(slot, position) && !(slot === "BN" && (position === "K" || position === "DEF"));

/** Up to two players for each spot who cost about what it has, never more; nobody is named
 * twice. The dearest spots choose first, and every spot gets one name before any gets two. */
export function examples(
  spots: readonly Spot[],
  dollars: Dollars,
  players: readonly Priced[],
): ReadonlyMap<string, readonly Priced[]> {
  const named = new Set<string>();
  const out = new Map<string, Priced[]>(spots.map((s) => [s.id, []]));
  const order = [...spots].sort((a, b) => (dollars[b.id] ?? 1) - (dollars[a.id] ?? 1));
  for (let round = 0; round < 2; round++) {
    for (const spot of order) {
      const most = dollars[spot.id] ?? 1;
      const next = players.find(
        (p) => p.price <= most && !named.has(p.id) && worthNaming(spot.slot, p.position),
      );
      // A second name is only worth printing when it costs about the same.
      const first = out.get(spot.id)?.[0];
      if (next === undefined || (first !== undefined && next.price < first.price * 0.75)) continue;
      named.add(next.id);
      out.get(spot.id)?.push(next);
    }
  }
  return out;
}

export interface Bought {
  readonly id: string;
  readonly name: string;
  readonly team: string | null;
  readonly position: Position | null;
  readonly paid: number;
}

/** What the plan says of each spot, for seating a player where he was meant to go. */
export interface Meant {
  readonly dollars: Dollars;
  /** The bare ids of the players wanted for each spot. */
  readonly wanted: ReadonlyMap<string, ReadonlySet<string>>;
}

/** The players the person already has (keepers, and any bought), each on a spot he fits: the
 * one he was planned for, then his own position, then a flex, then the bench; of two alike,
 * the one whose dollars are nearest what was paid. Those spots are not planned. */
export function seatBought(
  spots: readonly Spot[],
  bought: readonly Bought[],
  meant?: Meant,
): { readonly held: ReadonlyMap<string, Bought>; readonly open: readonly Spot[] } {
  const held = new Map<string, Bought>();
  const rank = (s: Spot, p: Bought): number => {
    if (meant?.wanted.get(s.id)?.has(bareId(p.id)) === true) return -1;
    return s.slot === p.position ? 0 : s.slot === "BN" ? 2 : 1;
  };
  const off = (s: Spot, p: Bought): number =>
    meant === undefined ? 0 : Math.abs((meant.dollars[s.id] ?? 1) - p.paid);
  for (const player of bought) {
    const spot = spots
      .filter((s) => !held.has(s.id) && fits(s.slot, player.position))
      .sort((a, b) => rank(a, player) - rank(b, player) || off(a, player) - off(b, player))[0];
    if (spot !== undefined) held.set(spot.id, player);
  }
  return { held, open: spots.filter((s) => !held.has(s.id)) };
}
