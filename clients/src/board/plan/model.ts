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
