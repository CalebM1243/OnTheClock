/**
 * The backup cheat sheet's numbers, worked out from what the server already answers
 * for a draft (`/live`, `/advice`, `/availability`): the user's pick numbers, tiers
 * per position, who is likely to last to each pick, and an auction's price lines.
 * Pure functions, no browser globals: the page prints what they return.
 */
import type {
  AvailabilityReport,
  DraftContext,
  Position,
  ServedAdvice,
  TradedPick,
} from "../core/api.gen";

export interface Row {
  readonly id: string;
  readonly name: string;
  readonly position: Position | null;
  readonly team: string | null;
  /** What the sheet ranks by: value over replacement (points when there is none). */
  readonly value: number;
  readonly points: number;
  /** Auction only: the price the room is likely to pay, and the most to bid. */
  readonly price: number | null;
  readonly bidUpTo: number | null;
}

export interface Tier {
  readonly number: number;
  readonly rows: readonly Row[];
}

export interface PositionTiers {
  readonly position: Position;
  readonly tiers: readonly Tier[];
}

export interface Window {
  readonly pickNo: number;
  readonly round: number;
  readonly roundPick: number;
  /** `model`: the server's pick predictions. `adp`: a rougher estimate from ADP. */
  readonly basis: "model" | "adp";
  /** Likely still there (at least half), best value first. */
  readonly targets: readonly Row[];
  /** Less likely to last, but worth the reach if he does. */
  readonly ifFalls: readonly Row[];
}

const POSITIONS: readonly Position[] = ["QB", "RB", "WR", "TE", "K", "DEF"];
const TARGETS_PER_WINDOW = 3;
const FALLS_PER_WINDOW = 2;
const TIER_DROP = 0.08;
/** A tier break needs a drop of this share of the position's best value. */

/** The rows an advice ranks, as the sheet shows them: best first. */
export function rowsOf(served: ServedAdvice): readonly Row[] {
  const auction = served.advice.auction;
  if (auction !== null) {
    return auction.options.map((o) => ({
      id: o.playerId,
      name: o.name,
      position: o.position,
      team: o.nflTeam,
      value: o.gain,
      points: o.points,
      price: o.price,
      bidUpTo: o.bidUpTo,
    }));
  }
  return served.advice.advice.options.map((o) => ({
    id: o.playerId,
    name: o.name,
    position: o.position,
    team: o.nflTeam,
    value: o.value ?? o.teamValue,
    points: o.points,
    price: null,
    bidUpTo: null,
  }));
}

/** Overall pick numbers of the team in `slot`, round by round. A snake reverses every
 * round; a third-round-reversal draft (`reversalRound` 3) repeats the round before it.
 * Picks the team traded away are left out, picks it was given are added. */
export function myPickNumbers(
  context: DraftContext,
  slot: number,
): readonly { pickNo: number; round: number; roundPick: number }[] {
  const { teams, rounds, draftType, reversalRound } = context.settings;
  if (draftType === "auction" || teams < 1 || slot < 1 || slot > teams) return [];
  const mine = context.slotToManagerId[String(slot)];
  const owner = (round: number, column: number): string | undefined => {
    const original = context.slotToManagerId[String(column)];
    const traded: TradedPick | undefined = context.tradedPicks.find(
      (t) => t.round === round && t.originalManagerId === original,
    );
    return traded?.ownerManagerId ?? original;
  };
  const picks: { pickNo: number; round: number; roundPick: number }[] = [];
  for (let round = 1; round <= rounds; round++) {
    const direction = reversalRound > 0 && round >= reversalRound ? round - 1 : round;
    const forward = draftType === "linear" || direction % 2 === 1;
    for (let column = 1; column <= teams; column++) {
      if (owner(round, column) !== mine) continue;
      const roundPick = forward ? column : teams + 1 - column;
      picks.push({ pickNo: (round - 1) * teams + roundPick, round, roundPick });
    }
  }
  return picks.sort((a, b) => a.pickNo - b.pickNo);
}

/** Split a position's players (best first) into tiers: a new tier starts where the
 * value drops by a good share of the position's best. */
export function tiersOf(rows: readonly Row[], count: number): readonly Tier[] {
  const shown = rows.slice(0, count);
  const best = shown[0]?.value ?? 0;
  const gap = Math.max(best * TIER_DROP, 1);
  const tiers: { number: number; rows: Row[] }[] = [];
  shown.forEach((row, i) => {
    const previous = shown[i - 1];
    if (previous === undefined || previous.value - row.value >= gap) {
      tiers.push({ number: tiers.length + 1, rows: [] });
    }
    tiers[tiers.length - 1]?.rows.push(row);
  });
  return tiers;
}

/** How many players of each position are worth a line: what the league starts, with
 * the flex spots shared out, times the teams, and some more for the bench. */
export function shownPerPosition(context: DraftContext): Record<Position, number> {
  const slots = context.roster.slots;
  const n = (slot: keyof typeof slots): number => slots[slot] ?? 0;
  const flex = n("FLEX") + n("WRRB_FLEX") + n("REC_FLEX") + n("SUPER_FLEX");
  const starters: Record<string, number> = {
    QB: n("QB") + n("SUPER_FLEX"),
    RB: n("RB") + flex / 2,
    WR: n("WR") + flex / 2,
    TE: n("TE"),
    K: n("K"),
    DEF: n("DEF"),
  };
  const out: Record<string, number> = {};
  for (const position of POSITIONS) {
    const filled = (starters[position] ?? 0) * context.settings.teams * 1.3;
    const cap = position === "K" || position === "DEF" ? 6 : 30;
    out[position] = starters[position] === 0 ? 0 : Math.min(cap, Math.max(6, Math.round(filled)));
  }
  return out;
}

export function tiersByPosition(
  rows: readonly Row[],
  context: DraftContext,
): readonly PositionTiers[] {
  const counts = shownPerPosition(context);
  return POSITIONS.filter((p) => counts[p] > 0).map((position) => ({
    position,
    tiers: tiersOf(
      rows.filter((r) => r.position === position),
      counts[position],
    ),
  }));
}

/** A rough chance a player of this ADP is still there at `pickNo` (a logistic curve
 * whose spread grows with the pick number). Only for picks the server's model has not
 * been asked about. */
export function adpChance(adp: number, pickNo: number): number {
  const spread = Math.max(2, pickNo * 0.12);
  return 1 / (1 + Math.exp(-(adp - pickNo) / spread));
}

function windowFor(
  pick: { pickNo: number; round: number; roundPick: number },
  chances: ReadonlyMap<string, number>,
  rows: readonly Row[],
  basis: "model" | "adp",
): Window {
  const known = rows.filter((r) => chances.has(r.id));
  const chance = (r: Row): number => chances.get(r.id) ?? 0;
  const byValue = [...known].sort((a, b) => b.value - a.value);
  const targets = byValue.filter((r) => chance(r) >= 0.5).slice(0, TARGETS_PER_WINDOW);
  const ifFalls = byValue
    .filter((r) => chance(r) >= 0.12 && chance(r) < 0.5)
    .slice(0, FALLS_PER_WINDOW);
  return { ...pick, basis, targets, ifFalls };
}

/** Targets for each of the team's picks. The server's predictions cover the team's
 * next three picks; the later ones use ADP alone. Without a report there are
 * no windows. */
export function windowsOf(
  picks: readonly { pickNo: number; round: number; roundPick: number }[],
  rows: readonly Row[],
  report: AvailabilityReport | null,
): readonly Window[] {
  if (report === null) return [];
  const modelled = new Map<number, Map<string, number>>();
  const adp = new Map<string, number>();
  for (const p of report.players) {
    adp.set(p.playerId, p.adp);
    const sets: [number | null, number | null][] = [
      [report.nextPickNo, p.pNext],
      [report.followingPickNo, p.pFollowing],
      [report.afterPickNo, p.pAfter],
    ];
    for (const [pickNo, chance] of sets) {
      if (pickNo === null || chance === null) continue;
      const map = modelled.get(pickNo) ?? new Map<string, number>();
      map.set(p.playerId, chance);
      modelled.set(pickNo, map);
    }
  }
  return picks.map((pick) => {
    const model = modelled.get(pick.pickNo);
    if (model !== undefined) return windowFor(pick, model, rows, "model");
    const estimated = new Map<string, number>();
    for (const [id, value] of adp) estimated.set(id, adpChance(value, pick.pickNo));
    return windowFor(pick, estimated, rows, "adp");
  });
}
