/**
 * What a league's scoring and lineup change (issue #2138): the Board's order for the league
 * beside its order for a usual one of the same size. Places are compared, never values,
 * which are on different scales in two leagues. Pure.
 */
import type { BoardPlayer } from "../core/api.gen";
import type { Format } from "../board/load";
import { boardFormat, lineupOf, type LeagueSetup } from "../site/league-setup";

/** Places past this are too deep to say anything about. */
const DEEPEST = 150;
/** A move smaller than this is noise. */
const LEAST = 3;
export const SHOWN = 10;
/** The places a position's average change is taken over. */
const AVERAGED = 100;

/** The league's Board and the usual one for as many teams. */
export function formats(setup: LeagueSetup): { readonly league: Format; readonly usual: Format } {
  const pool = setup.rookie === undefined ? {} : { pool: "rookies" as const };
  return {
    league: { ...boardFormat(setup), ...pool },
    usual: { scoring: "half", superflex: false, teams: setup.teams, passTd: 4, ...pool },
  };
}

const USUAL_SPOTS = [
  ["RB", 2, "starting running back"],
  ["WR", 2, "starting wide receiver"],
  ["TE", 1, "starting tight end"],
  ["FLEX", 1, "flex spot"],
  ["WRRB_FLEX", 0, "running back or receiver flex spot"],
  ["REC_FLEX", 0, "receiver or tight end flex spot"],
  ["K", 1, "kicker"],
  ["DEF", 1, "defense"],
] as const;

/** The starting spots that differ from the usual lineup, one line each. */
function spots(setup: LeagueSetup): string[] {
  return USUAL_SPOTS.flatMap(([slot, usual, name]) => {
    const n = setup.slots[slot] ?? 0;
    if (n === usual) return [];
    return [`${n} ${name}${n === 1 ? "" : "s"}, not ${usual}`];
  });
}

const CATCHES = {
  ppr: "A full point for each catch, not half a point",
  std: "No points for a catch, not half a point",
  half: null,
} as const;

/** The league's settings that differ from the usual, in words; none for a usual league. */
export function differences(setup: LeagueSetup): readonly string[] {
  const lineup = lineupOf(setup.slots);
  const { league } = formats(setup);
  return [
    CATCHES[setup.scoring],
    setup.passTd === 6 ? "6 points for a passing touchdown, not 4" : null,
    lineup === "sf" ? "A superflex spot, where a second quarterback can start" : null,
    lineup === "2qb" ? "2 starting quarterbacks, not 1" : null,
    setup.tePremium > 0 ? `Tight ends get ${setup.tePremium} more points a catch` : null,
    ...(league.slots === undefined ? [] : spots(setup)),
  ].filter((line): line is string => line !== null);
}

export interface Move {
  readonly player: BoardPlayer;
  /** His place among all players, here and in the usual league. */
  readonly here: number;
  readonly usual: number;
}

/** Players on both lists who are early enough on one of them. */
function both(league: readonly BoardPlayer[], usual: readonly BoardPlayer[]): Move[] {
  const places = new Map(usual.map((p) => [p.playerId, p.valueRank]));
  return league.flatMap((player) => {
    const was = places.get(player.playerId);
    if (was === undefined || Math.min(was, player.valueRank) > DEEPEST) return [];
    return [{ player, here: player.valueRank, usual: was }];
  });
}

/** A move counts for more the earlier it happens: 40th to 28th beats 140th to 120th. */
const weight = (move: Move): number =>
  Math.abs(move.usual - move.here) / (Math.min(move.usual, move.here) + 10);

export interface Changes {
  readonly up: readonly Move[];
  readonly down: readonly Move[];
  readonly positions: readonly { readonly position: string; readonly places: number }[];
}

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;

export function changes(league: readonly BoardPlayer[], usual: readonly BoardPlayer[]): Changes {
  const moves = both(league, usual);
  const most = (sign: 1 | -1): Move[] =>
    moves
      .filter((m) => sign * (m.usual - m.here) >= LEAST)
      .sort((a, b) => weight(b) - weight(a) || a.here - b.here)
      .slice(0, SHOWN);
  const positions = POSITIONS.flatMap((position) => {
    const early = moves.filter((m) => m.player.position === position && m.here <= AVERAGED);
    if (early.length === 0) return [];
    const total = early.reduce((sum, m) => sum + m.usual - m.here, 0);
    return [{ position, places: Math.round(total / early.length) }];
  });
  return { up: most(1), down: most(-1), positions };
}

export const PLURALS: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
  K: "Kickers",
  DEF: "Defenses",
};

/** "Tight ends count for more: 5 of the 10 biggest climbers.", when a position makes up
 * four or more of them. */
export function headline(moves: readonly Move[], way: "more" | "less"): string | null {
  const counts = new Map<string, number>();
  for (const { player } of moves) {
    if (player.position !== null) {
      counts.set(player.position, (counts.get(player.position) ?? 0) + 1);
    }
  }
  const [position, count] = [...counts].sort((a, b) => b[1] - a[1])[0] ?? ["", 0];
  if (count < 4) return null;
  const which = way === "more" ? "climbers" : "drops";
  const name = PLURALS[position] ?? position;
  return `${name} count for ${way}: ${count} of the ${moves.length} biggest ${which}.`;
}
