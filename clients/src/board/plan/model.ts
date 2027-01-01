/** My plan (#2712): the rounds, the pick each comes with, and the changes to a plan. */
import type { BoardPlayer, PlanPlayer, PlanRound } from "../../core/api.gen";
import { spotPicks } from "../../core/pick-order";
import { ordinal } from "../../core/ordinal";
import type { LeagueSetup } from "../../site/league-setup";

export const MAX_ROUNDS = 25;
export const CHOICES = 4;
export const NOTE_LIMIT = 200;
/** A draft's length when the lineup isn't known. */
const ROUNDS = 16;
/** How many of the person's own list are offered for an empty round. */
export const OFFERED = 6;

/** The key a league's plan is saved under. */
export function leagueKey(source: LeagueSetup["source"]): string {
  return source.kind === "typed" ? "none" : `${source.kind}:${source.id}`;
}

export interface PlanRow {
  readonly round: number;
  /** The overall numbers of the person's picks in the round; `null`: spot not known. */
  readonly picks: readonly number[] | null;
}

/** A row a round. `own` is the draft's own list of the person's picks, traded ones
 * counted; without it they are worked out from the spot. */
export function planRows(setup: LeagueSetup, own?: readonly number[]): readonly PlanRow[] {
  const teams = setup.leagueTeams ?? setup.teams;
  const spots = Object.values(setup.slots).reduce((sum, n) => sum + (n ?? 0), 0);
  const count = Math.min(spots || ROUNDS, MAX_ROUNDS);
  const picks =
    own ?? spotPicks(teams, count, setup.slot, setup.linear === true).map((p) => p.pickNo);
  return Array.from({ length: count }, (_, i) => ({
    round: i + 1,
    picks: picks.length === 0 ? null : picks.filter((p) => Math.ceil(p / teams) === i + 1),
  }));
}

export function rowTitle(row: PlanRow): string {
  const name = `Round ${String(row.round)}`;
  if (row.picks === null) return name;
  if (row.picks.length === 0) return `${name}, no pick`;
  return `${name}, pick${row.picks.length === 1 ? "" : "s"} ${row.picks.join(" and ")}`;
}

export function spotWords(madeFor: number | null | undefined, now: number): string | null {
  if (!madeFor || now === 0 || madeFor === now) return null;
  return `Made for spot ${String(madeFor)}, you now pick ${ordinal(now)}.`;
}

export const planned = (p: BoardPlayer): PlanPlayer => ({
  playerId: p.playerId,
  name: p.name,
  position: p.position,
  team: p.team,
});

export function roundOf(rounds: readonly PlanRound[], round: number): PlanRound {
  return rounds.find((r) => r.round === round) ?? { round, players: [], note: "" };
}

/** The plan with one round replaced; a round with nothing in it is left out. */
export function withRound(rounds: readonly PlanRound[], next: PlanRound): PlanRound[] {
  const others = rounds.filter((r) => r.round !== next.round);
  const empty = (next.players ?? []).length === 0 && !next.note;
  return (empty ? others : [...others, next]).sort((a, b) => a.round - b.round);
}

/** The other rounds that hold him, to mark a player planned twice. */
export function alsoIn(rounds: readonly PlanRound[], round: number, id: string): number[] {
  return rounds
    .filter((r) => r.round !== round && (r.players ?? []).some((p) => p.playerId === id))
    .map((r) => r.round);
}

/** Who on the person's own list usually lasts until `pick`, earliest first: the rule of the
 * card before the draft (`aroundPick`). */
export function lastsUntil(list: readonly BoardPlayer[], pick: number): readonly BoardPlayer[] {
  return list
    .filter((p) => p.adp !== null && p.adp >= pick - 1)
    .sort((a, b) => (a.adp ?? 0) - (b.adp ?? 0))
    .slice(0, OFFERED);
}

/** How many are offered as chips for a round with room. */
export const LIKELY = 4;

export interface Likely {
  readonly player: BoardPlayer;
  /** From the person's own list. */
  readonly listed: boolean;
}

/** Whom to offer for a pick: who usually lasts until it, from the person's own list first
 * and then the board's by our value. Nobody planned already. */
export function likelyFor(
  board: readonly BoardPlayer[],
  list: readonly BoardPlayer[],
  pick: number,
  planned: ReadonlySet<string>,
): readonly Likely[] {
  const free = (p: BoardPlayer): boolean => !planned.has(p.playerId);
  const mine = lastsUntil(list.filter(free), pick).slice(0, LIKELY);
  const held = new Set(mine.map((p) => p.playerId));
  const rest = board
    .filter((p) => free(p) && !held.has(p.playerId) && p.adp !== null && p.adp >= pick - 1)
    .sort((a, b) => a.valueRank - b.valueRank)
    .slice(0, LIKELY - mine.length);
  return [
    ...mine.map((player) => ({ player, listed: true })),
    ...rest.map((player) => ({ player, listed: false })),
  ];
}

/** Every player in any round. */
export function allPlanned(rounds: readonly PlanRound[]): ReadonlySet<string> {
  return new Set(rounds.flatMap((r) => (r.players ?? []).map((p) => p.playerId)));
}

/** The round "Add to plan" starts at: the one with room whose pick is nearest his usual
 * pick (the round he usually goes in, without a spot); else the first. */
export function startRound(
  rows: readonly PlanRow[],
  rounds: readonly PlanRound[],
  usual: number | null,
  teams: number,
): number {
  const open = rows.filter((row) => (roundOf(rounds, row.round).players ?? []).length < CHOICES);
  if (usual === null) return open[0]?.round ?? 1;
  const away = (row: PlanRow): number =>
    row.picks === null
      ? Math.abs(row.round - Math.ceil(usual / teams)) * teams
      : Math.min(...row.picks.map((pick) => Math.abs(pick - usual)));
  const near = open.filter((row) => row.picks === null || row.picks.length > 0);
  const best = near.reduce<PlanRow | undefined>(
    (was, row) => (was === undefined || away(row) < away(was) ? row : was),
    undefined,
  );
  return best?.round ?? open[0]?.round ?? 1;
}

/** "Pick 3, 22, 27…", and how many rounds hold a plan. */
export function summary(rows: readonly PlanRow[], rounds: readonly PlanRound[]): string {
  const picks = rows.flatMap((row) => row.picks ?? []);
  const done = rows.filter((row) => (roundOf(rounds, row.round).players ?? []).length > 0).length;
  const count = `${done} of ${rows.length} rounds planned.`;
  return picks.length === 0 ? count : `Pick ${picks.join(", ")}. ${count}`;
}

/** The key of the plan for a draft: its own league's; one with no league (a practice draft)
 * goes by the league chosen on this site. */
export function draftKey(
  context: { readonly leagueId: string | null; readonly platform: string },
  source: LeagueSetup["source"],
): string {
  return context.leagueId ? `${context.platform}:${context.leagueId}` : leagueKey(source);
}

/** A player as the Board, the plan and the draft room name him. A practice draft's pick
 * carries Sleeper's bare id; a player of another kind brings his own prefix ("espn:"). */
export const planKey = (id: string): string => (id.includes(":") ? id : `sleeper:${id}`);
