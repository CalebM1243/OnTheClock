/**
 * The cheat sheet's numbers, worked out from what the server already answers
 * for a draft (`/live`, `/advice`, `/availability`): the user's pick numbers, tiers
 * per position, who is likely to last to each pick, and an auction's price lines.
 * Pure functions, no browser globals: the page prints what they return.
 */
import { pickOf, runsForward } from "../core/pick-order";
import { bareId } from "../core/player-id";
import { tagOf, type PlayerTag } from "../core/tags";
import type {
  AvailabilityReport,
  Call,
  DraftContext,
  DraftSnapshot,
  Position,
  ServedAdvice,
  SheetPlayer,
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
  /** His place on the draft room's list, when known. */
  readonly adp: number | null;
  /** His injury status as the projections list it (`IR`, `Questionable` ...), when any. */
  readonly injury?: string | null;
  /** His team's week off, when the server knows it. */
  readonly bye?: number;
  /** The person's own call on him, counted in his numbers here (#3111). */
  readonly call?: Call;
  /** With `call`: his points without it. */
  readonly listedPoints?: number;
  /** A keeper league has kept him: his own league's word, or the person's Keepers page. */
  readonly kept?: "league" | "yours";
}

/** Statuses of a player who is not playing: left out of the tiers, listed apart. */
const UNAVAILABLE: ReadonlySet<string> = new Set(["IR", "OUT", "PUP"]);

export function isUnavailable(row: Row): boolean {
  return (
    // A call of the person's own puts him back among the others, as the server does.
    row.call === undefined &&
    row.injury !== undefined &&
    row.injury !== null &&
    UNAVAILABLE.has(row.injury.trim().toUpperCase())
  );
}

/** The person's targets who are listed out (injured reserve, out, PUP), best value
 * first: the sheet names them in one line. Tags only select; nothing else changes. */
export function targetsOut(
  rows: readonly Row[],
  tags: ReadonlyMap<string, PlayerTag>,
): readonly Row[] {
  return rows
    .filter((r) => isUnavailable(r) && tagOf(tags, r.id)?.tag === "target")
    .sort((a, b) => b.value - a.value);
}

/** How many of the person's targets are not on the sheet at all: the server sends only
 * the most valuable players, so a hurt or deep target can be missing. Players already
 * taken in a draft that has begun are left out of the count (`takenIds`). */
export function targetsMissing(
  rows: readonly Row[],
  tags: ReadonlyMap<string, PlayerTag>,
  takenIds: ReadonlySet<string> = new Set(),
): number {
  const onSheet = new Set(rows.map((r) => bareId(r.id)));
  let missing = 0;
  for (const t of tags.values()) {
    if (t.tag !== "target") continue;
    const id = bareId(t.playerId);
    if (!onSheet.has(id) && !takenIds.has(id)) missing += 1;
  }
  return missing;
}

export interface Tier {
  readonly number: number;
  readonly rows: readonly Row[];
}

export interface PositionTiers {
  readonly position: Position;
  readonly tiers: readonly Tier[];
  /** Players listed injured reserve / out / PUP: not in the tiers. */
  readonly out: readonly Row[];
}

export interface Window {
  readonly pickNo: number;
  readonly round: number;
  readonly roundPick: number;
  /** `model`: the server's pick predictions. `adp`: a rougher estimate from ADP. */
  readonly basis: "model" | "adp";
  /** Likely still there (at least half) and likely gone by the team's next pick that
   * is at least half a round away (at a turn, the next pick comes right after this
   * one, so it is the next turn): take one of them here or lose him. Best value first. */
  readonly targets: readonly Row[];
  /** Less likely to last, but worth the reach if he does. */
  readonly ifFalls: readonly Row[];
}

const POSITIONS: readonly Position[] = ["QB", "RB", "WR", "TE", "K", "DEF"];
const TARGETS_PER_WINDOW = 4;
const FALLS_PER_WINDOW = 2;
/** Injured players listed apart per position, at most. */
const OUT_SHOWN = 5;
/** A tier break needs a drop of this share of the position's best value. */
const TIER_DROP = 0.08;

/** The rows the sheet ranks, best first: the whole board when the server sent it
 * (with an auction's prices on the players it prices), else the advice's options. */
export function rowsOf(served: ServedAdvice, board: readonly SheetPlayer[] = []): readonly Row[] {
  const auction = served.advice.auction;
  const priced = new Map((auction?.options ?? []).map((o) => [o.playerId, o]));
  if (board.length > 0) {
    return board.map((p) => ({
      id: p.playerId,
      name: p.name,
      position: p.position,
      team: p.nflTeam,
      value: p.value,
      points: p.points,
      price: p.price ?? priced.get(p.playerId)?.price ?? null,
      bidUpTo: p.bidUpTo ?? priced.get(p.playerId)?.bidUpTo ?? null,
      adp: p.adp,
      injury: p.injury ?? null,
      ...(p.bye === undefined ? {} : { bye: p.bye }),
      ...(p.call === undefined ? {} : { call: p.call, listedPoints: p.listedPoints ?? p.points }),
    }));
  }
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
      adp: null,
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
    adp: null,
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
    const forward = runsForward(round, draftType === "linear", reversalRound);
    for (let column = 1; column <= teams; column++) {
      if (owner(round, column) !== mine) continue;
      picks.push(pickOf(round, column, teams, forward));
    }
  }
  return picks.sort((a, b) => a.pickNo - b.pickNo);
}

/** The team's picks still to be made. Keepers put picks of later rounds on the board before
 * the draft reaches them, so the count of picks made says nothing about where it is. */
export function picksToCome(
  snapshot: DraftSnapshot,
  slot: number,
): ReturnType<typeof myPickNumbers> {
  if (snapshot.status === "complete") return [];
  const made = new Set((snapshot.picks ?? []).map((p) => p.pickNo));
  const next = snapshot.onTheClock?.pickNo ?? 1;
  return myPickNumbers(snapshot.context, slot).filter(
    (p) => p.pickNo >= next && !made.has(p.pickNo),
  );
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
  // A superflex spot is counted for the quarterbacks (who almost always fill it).
  const flex = n("FLEX") + n("WRRB_FLEX") + n("REC_FLEX");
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
  /** The projections are a stand-in season's: its injury statuses only badge (nobody is
   * moved out of the tiers on a status from a season that is over). */
  standsIn = false,
): readonly PositionTiers[] {
  const counts = shownPerPosition(context);
  return POSITIONS.filter((p) => counts[p] > 0).map((position) => {
    const ofPosition = rows.filter((r) => r.position === position);
    return {
      position,
      tiers: tiersOf(
        ofPosition.filter((r) => standsIn || !isUnavailable(r)),
        counts[position],
      ),
      out: standsIn ? [] : ofPosition.filter(isUnavailable).slice(0, OUT_SHOWN),
    };
  });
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
  later: ReadonlyMap<string, number> | null,
  rows: readonly Row[],
  basis: "model" | "adp",
): Window {
  // The odds name a Sleeper player by his bare id, the board by `sleeper:<id>`.
  const chance = (r: Row): number => chances.get(bareId(r.id)) ?? 0;
  const lasts = (r: Row): boolean => (later?.get(bareId(r.id)) ?? 0) >= 0.5;
  const byValue = rows.filter((r) => chances.has(bareId(r.id))).sort((a, b) => b.value - a.value);
  // Worth taking here: likely still there now, and likely gone by the team's next
  // pick (one who will still be there then can wait).
  const targets = byValue.filter((r) => chance(r) >= 0.5 && !lasts(r)).slice(0, TARGETS_PER_WINDOW);
  const ifFalls = byValue
    .filter((r) => chance(r) >= 0.12 && chance(r) < 0.5)
    .slice(0, FALLS_PER_WINDOW);
  return { ...pick, basis, targets, ifFalls };
}

/** Each player's chance per pick the server's predictions cover, and the ADP the
 * report knows. */
function readReport(report: AvailabilityReport | null): {
  modelled: Map<number, Map<string, number>>;
  adp: Map<string, number>;
} {
  const modelled = new Map<number, Map<string, number>>();
  const adp = new Map<string, number>();
  for (const p of report?.players ?? []) {
    adp.set(bareId(p.playerId), p.adp);
    const sets: [number | null, number | null][] = [
      [report?.nextPickNo ?? null, p.pNext],
      [report?.followingPickNo ?? null, p.pFollowing],
      [report?.afterPickNo ?? null, p.pAfter],
    ];
    for (const [pickNo, chance] of sets) {
      if (pickNo === null || chance === null) continue;
      const map = modelled.get(pickNo) ?? new Map<string, number>();
      map.set(bareId(p.playerId), chance);
      modelled.set(pickNo, map);
    }
  }
  return { modelled, adp };
}

/** Targets for each of the team's picks. The server's predictions cover the team's
 * next three picks; the others use ADP alone (the report's, else the board's). With
 * no ADP at all there are no windows. */
export function windowsOf(
  picks: readonly { pickNo: number; round: number; roundPick: number }[],
  rows: readonly Row[],
  report: AvailabilityReport | null,
  teams = 0,
): readonly Window[] {
  // Odds that name none of the board's players (ids spelled some third way) are as good
  // as none: use the board's ADP rather than a table of blanks.
  const known = new Set(rows.map((r) => bareId(r.id)));
  const matches = (report?.players ?? []).some((p) => known.has(bareId(p.playerId)));
  const { modelled, adp } = readReport(matches ? report : null);
  if (adp.size === 0) {
    for (const row of rows) if (row.adp !== null) adp.set(bareId(row.id), row.adp);
  }
  if (adp.size === 0 && modelled.size === 0) return [];
  const chances = picks.map((pick) => {
    const model = modelled.get(pick.pickNo);
    if (model !== undefined) return { basis: "model" as const, map: model };
    const estimated = new Map<string, number>();
    for (const [id, value] of adp) estimated.set(id, adpChance(value, pick.pickNo));
    return { basis: "adp" as const, map: estimated };
  });
  return picks.map((pick, i) => {
    const here = chances[i];
    // "Gone by my next pick": the first later pick at least half a round away, so at a
    // turn of a snake (two picks in a row) both picks are judged against the next turn.
    // With none that far, this is the team's last turn: now or never, as at the last pick.
    // (Without a team count `half` is 0: the next pick, as before.)
    const half = Math.floor(teams / 2);
    const farther = picks.findIndex((q, j) => j > i && q.pickNo - pick.pickNo >= half);
    const later = (farther >= 0 ? chances[farther]?.map : undefined) ?? null;
    return windowFor(pick, here?.map ?? new Map(), later, rows, here?.basis ?? "adp");
  });
}

/** Picks directly after one another (a snake's turn; three after a trade) are one row. */
export function turnsOf(windows: readonly Window[]): readonly (readonly Window[])[] {
  const turns: Window[][] = [];
  for (const window of windows) {
    const turn = turns[turns.length - 1];
    if (turn !== undefined && window.pickNo === (turn[turn.length - 1]?.pickNo ?? 0) + 1) {
      turn.push(window);
    } else turns.push([window]);
  }
  return turns;
}

/** True when every pick of a turn lists the same players, so they are printed once. */
export function sameRows(lists: readonly (readonly Row[])[]): boolean {
  const names = lists.map((rows) => rows.map((r) => r.id).join(" "));
  return names.every((n) => n === names[0]);
}

/** A player's two prices in an auction, as the cheat sheet and the tier list write them:
 * what the room is likely to pay, and the most worth bidding when that is more. */
export function priceText(price: number, bidUpTo: number | null): string {
  return bidUpTo !== null && bidUpTo > price ? `$${price}–$${bidUpTo}` : `$${price}`;
}
