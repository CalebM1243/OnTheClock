/**
 * From a change the person confirmed and the team as ESPN has it this minute, the moves to
 * send, or why not to (issue #2010). Pure: no network, no clock.
 *
 * The rule: send nothing unless ESPN shows exactly the team that was on the screen. One
 * player more, fewer or elsewhere and the person looks again first.
 */
import type { OrderOut } from "../core/api.gen";
import { isRecord } from "../core/guards";
import type { OrderReason } from "../core/lineup-order";

const BENCH = 20;
const RESERVE = 21;

declare const checked: unique symbol;

export interface LineupItem {
  readonly playerId: number;
  readonly from: number;
  readonly to: number;
}

/** Moves within one team's lineup, checked against a fresh read. Only {@link planChange}
 * makes one, and it is all that espn-write.ts takes: an add, a drop or a trade has no way in. */
export interface LineupChange {
  readonly [checked]: true;
  readonly leagueId: string;
  readonly season: number;
  readonly week: number;
  readonly teamId: number;
  /** The team's one manager, as ESPN's read names them; null when there are several. */
  readonly memberId: string | null;
  readonly items: readonly LineupItem[];
}

interface Spot {
  readonly slot: number;
  readonly locked: boolean;
  readonly eligible: readonly number[];
}

interface Team {
  readonly spots: ReadonlyMap<number, Spot>;
  readonly owners: readonly string[];
}

const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const whole = (value: unknown): value is number => Number.isInteger(value);

function spotOf(entry: unknown): [number, Spot] | null {
  if (!isRecord(entry) || !isRecord(entry.playerPoolEntry)) return null;
  const pool = entry.playerPoolEntry;
  if (!isRecord(pool.player) || !whole(pool.player.id) || !whole(entry.lineupSlotId)) return null;
  return [
    pool.player.id,
    {
      slot: entry.lineupSlotId,
      locked: pool.lineupLocked === true || entry.lineupLocked === true,
      eligible: list(pool.player.eligibleSlots).filter(whole),
    },
  ];
}

/** The team in ESPN's answer; null when any part of it can't be read. */
function teamOf(league: unknown, teamId: number): Team | null {
  if (!isRecord(league)) return null;
  const found = list(league.teams).filter((t) => isRecord(t) && t.id === teamId);
  const team = found[0];
  if (found.length !== 1 || !isRecord(team) || !isRecord(team.roster)) return null;
  const spots = new Map<number, Spot>();
  for (const entry of list(team.roster.entries)) {
    const spot = spotOf(entry);
    if (spot === null || spots.has(spot[0])) return null;
    spots.set(...spot);
  }
  const owners = list(team.owners).filter(
    (o): o is string => typeof o === "string" && /^\{[0-9A-Fa-f-]{36}\}$/.test(o),
  );
  return { spots, owners };
}

/** The week ESPN is in, only when every place that says it agrees. */
function sameWeek(league: Record<string, unknown>, week: number): boolean {
  const latest = isRecord(league.status) ? league.status.latestScoringPeriod : undefined;
  return league.scoringPeriodId === week && (!whole(latest) || latest === week);
}

const sameSpots = (team: Team, spots: ReadonlyMap<number, number>): boolean =>
  team.spots.size === spots.size && [...spots].every(([id, s]) => team.spots.get(id)?.slot === s);

/** How many of each lineup spot the league has. */
function countsOf(league: Record<string, unknown>): Record<string, unknown> {
  const settings = isRecord(league.settings) ? league.settings : {};
  const roster = isRecord(settings.rosterSettings) ? settings.rosterSettings : {};
  return isRecord(roster.lineupSlotCounts) ? roster.lineupSlotCounts : {};
}

/** Whether every spot the moves fill exists and isn't filled twice. */
function fits(league: Record<string, unknown>, after: ReadonlyMap<number, number>, to: number[]) {
  const counts = countsOf(league);
  return to.every((slot) => {
    const held = [...after.values()].filter((s) => s === slot).length;
    const most = counts[String(slot)];
    return whole(most) && held <= most;
  });
}

function moveProblem(item: LineupItem, spot: Spot | undefined): OrderReason | null {
  if (spot === undefined || spot.slot !== item.from || item.from === item.to) return "changed";
  if (item.from === RESERVE || item.to === RESERVE) return "refused";
  if (spot.locked) return "started";
  return item.to === BENCH || spot.eligible.includes(item.to) ? null : "refused";
}

/** Why this isn't the league, season or week of the order; null when it is. */
function otherLeague(order: OrderOut, league: Record<string, unknown>): OrderReason | null {
  if (league.id !== undefined && league.id !== Number(order.leagueId)) return "not_yours";
  const sameSeason = league.seasonId === undefined || league.seasonId === order.season;
  return sameSeason && sameWeek(league, order.week) ? null : "changed";
}

/** Why the moves can't be made from the team as it is now; null when they can. */
function problemOf(
  order: OrderOut,
  league: Record<string, unknown>,
  team: Team,
  items: readonly LineupItem[],
): OrderReason | null {
  if (items.length === 0 || new Set(items.map((i) => i.playerId)).size !== items.length)
    return "refused";
  // A started game first: it is the more useful thing to say when both are so.
  const problems = items.map((item) => moveProblem(item, team.spots.get(item.playerId)));
  if (problems.includes("started")) return "started";
  if (!sameSpots(team, new Map(order.before.map((s) => [s.playerId, s.slot])))) return "changed";
  const problem = problems.find((p) => p !== null);
  if (problem !== undefined && problem !== null) return problem;
  const to = items.map((i) => i.to);
  return fits(league, afterOf(order), to) ? null : "refused";
}

/** The moves to send, or why nothing is sent. */
export function planChange(
  order: OrderOut,
  league: unknown,
): { readonly change: LineupChange } | { readonly refused: OrderReason } {
  if (!isRecord(league)) return { refused: "no_answer" };
  const other = otherLeague(order, league);
  if (other !== null) return { refused: other };
  const team = teamOf(league, order.teamId);
  if (team === null) return { refused: "not_yours" };
  const items = order.moves.map((m) => ({
    playerId: m.playerId,
    from: m.fromSlot,
    to: m.toSlot,
  }));
  const problem = problemOf(order, league, team, items);
  if (problem !== null) return { refused: problem };
  const { leagueId, season, week, teamId } = order;
  const memberId = team.owners.length === 1 ? (team.owners[0] as string) : null;
  return {
    change: { leagueId, season, week, teamId, memberId, items } as unknown as LineupChange,
  };
}

function afterOf(order: OrderOut): Map<number, number> {
  const after = new Map(order.before.map((s) => [s.playerId, s.slot]));
  for (const move of order.moves) after.set(move.playerId, move.toSlot);
  return after;
}

/** Whether ESPN now shows every move made. Players who didn't move may have been changed
 * by the person meanwhile; that isn't about this change. */
export function isMade(order: OrderOut, league: unknown): boolean {
  const team = teamOf(league, order.teamId);
  return team !== null && order.moves.every((m) => team.spots.get(m.playerId)?.slot === m.toSlot);
}
