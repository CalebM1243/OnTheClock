/** All rosters (issue #2309): what each column holds and the order of the columns. */
import type { TradeLeagueOut, TradePlayerOut, TradeTeamOut } from "../core/api.gen";

export const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
export const DEFENDERS = "Defenders";
export type Choice = "All" | (typeof POSITIONS)[number] | typeof DEFENDERS;
export type Order = "table" | "strongest" | "name";

export const groupOf = (player: TradePlayerOut): string =>
  (POSITIONS as readonly string[]).includes(player.position ?? "")
    ? (player.position as string)
    : DEFENDERS;

/** The chips: a league without defenders has no chip for them. */
export function choices(league: TradeLeagueOut): readonly Choice[] {
  const idp = league.teams.some((t) => t.players.some((p) => groupOf(p) === DEFENDERS));
  return ["All", ...POSITIONS, ...(idp ? [DEFENDERS as typeof DEFENDERS] : [])];
}

/** Points are the Trades tab's: none once no week is counted or nothing was projected. */
export const hasPoints = (league: TradeLeagueOut): boolean =>
  league.weeksCounted > 0 && Boolean(league.projectionsAt);

/** Best first, a player without a number at the end; by name where there are no points. */
export function ranked(players: readonly TradePlayerOut[], points: boolean): TradePlayerOut[] {
  return [...players].sort(
    (a, b) =>
      (points
        ? Number(a.unrated === true) - Number(b.unrated === true) || b.rosPoints - a.rosPoints
        : 0) || a.name.localeCompare(b.name),
  );
}

export interface Column {
  readonly team: TradeTeamOut;
  /** Position groups in the page's order, without the reserve. */
  readonly groups: readonly (readonly [string, readonly TradePlayerOut[]])[];
  readonly reserve: readonly TradePlayerOut[];
  /** The expected points of those shown outside the reserve. */
  readonly sum: number;
}

function column(team: TradeTeamOut, choice: Choice, points: boolean): Column {
  const held = new Set(team.reserve);
  const shown = team.players.filter((p) => choice === "All" || groupOf(p) === choice);
  const active = shown.filter((p) => !held.has(p.playerId));
  return {
    team,
    groups: [...POSITIONS, DEFENDERS]
      .map(
        (g) =>
          [
            g,
            ranked(
              active.filter((p) => groupOf(p) === g),
              points,
            ),
          ] as const,
      )
      .filter(([, players]) => players.length > 0),
    reserve: ranked(
      shown.filter((p) => held.has(p.playerId)),
      points,
    ),
    sum: active.reduce((total, p) => total + (p.unrated === true ? 0 : p.rosPoints), 0),
  };
}

/** Wins with half for a tie, from the record as the server writes it ("7-3" or "7-3-1"). */
export function winsOf(record: string): number {
  const [wins = 0, , ties = 0] = record.split("-").map(Number);
  return (Number.isFinite(wins) ? wins : 0) + (Number.isFinite(ties) ? ties : 0) / 2;
}

/** Every team with players (a team that is out has none), your own first. */
export function columns(league: TradeLeagueOut, choice: Choice, order: Order): Column[] {
  const points = hasPoints(league);
  const by: Record<Order, (a: Column, b: Column) => number> = {
    table: (a, b) =>
      winsOf(b.team.record) - winsOf(a.team.record) ||
      (b.team.pointsFor ?? 0) - (a.team.pointsFor ?? 0),
    strongest: (a, b) => (points ? b.sum - a.sum : 0),
    name: () => 0,
  };
  return league.teams
    .filter((t) => t.players.length > 0)
    .map((t) => column(t, choice, points))
    .sort(
      (a, b) =>
        Number(b.team.mine) - Number(a.team.mine) ||
        by[order](a, b) ||
        a.team.label.localeCompare(b.team.label),
    );
}
