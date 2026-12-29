/**
 * "Your players" (issue #2036): every league's answers joined by player, to say whom you
 * have the most of and whom you also play against. No browser globals here.
 *
 * Sites number players differently, so two leagues' player is one man only where name,
 * position and club all agree. Where one site has two of them that agree, nothing says
 * which is the other site's man, and each stays apart.
 */
import type { LineupPlayerOut, MatchupOut, WaiverPlayer } from "../core/api.gen";
import { outOf } from "./guillotine-week";
import { leagueKey, type MyLeague } from "./all-leagues";
import type { Platform } from "./load";
import type { Work } from "./this-week";

export interface Held {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  readonly injury: string | null;
  /** What he has scored, else what he is expected to; `null` when the league doesn't say. */
  readonly points: number | null;
}

/** One league's players: yours, started or not, and the ones started against you. */
export interface LeagueRoster {
  readonly league: MyLeague;
  readonly starts: readonly Held[];
  readonly bench: readonly Held[];
  readonly against: readonly Held[];
  /** Nothing says who is on your bench: only your starters are counted. */
  readonly noBench?: boolean;
}

/** Out of the running: nothing of this league is counted. */
export function isOut(work: Work): boolean {
  const lineup = work.mine;
  if (lineup?.knockedOut || outOf(work.theirs?.guillotine)) return true;
  return lineup?.playoffs?.state === "out" && lineup.opponent === null;
}

/** A week with another team to play, so both lineups can be asked for. */
export const hasOpponent = (work: Work): boolean =>
  work.mine !== null && !work.mine.survive && work.mine.opponent !== null;

const held = (player: LineupPlayerOut): Held => ({
  playerId: player.playerId,
  name: player.name,
  position: player.position,
  team: player.team,
  injury: player.injury,
  points: player.scored ?? player.counted ?? player.projected,
});

const fromWaivers = (player: WaiverPlayer): Held => ({
  playerId: player.playerId,
  name: player.name,
  position: player.position,
  team: player.team,
  injury: player.injury,
  points: player.shown ? (player.shown.counted ?? player.shown.projected) : null,
});

const there = <T>(players: readonly (T | null)[]): T[] =>
  players.filter((player): player is T => player !== null);

/** From both lineups of the matchup. */
export function fromMatchup(league: MyLeague, both: MatchupOut): LeagueRoster {
  return {
    league,
    starts: there(both.seats.map((seat) => seat.mine)).map(held),
    bench: both.mine.bench.map(held),
    against: there(both.seats.map((seat) => seat.theirs)).map(held),
  };
}

/** A week without an opponent: your own lineup, and your bench from the waiver answer. */
export function fromLineup(league: MyLeague, work: Work): LeagueRoster | null {
  const lineup = work.mine;
  if (lineup === null) return null;
  const set = lineup.startersKnown ? lineup.setSeats : undefined;
  const starts = there((set ?? lineup.best).map((seat) => seat.player)).map(held);
  const started = new Set(starts.map((player) => player.playerId));
  const roster = work.theirs?.roster ?? [];
  const bench = roster.filter((player) => !started.has(player.playerId)).map(fromWaivers);
  return { league, starts, bench, against: [], noBench: work.theirs === null };
}

export interface PlayerRow {
  readonly key: string;
  /** As the first of your leagues has him. */
  readonly player: Held;
  readonly platform: Platform;
  readonly starts: readonly MyLeague[];
  readonly bench: readonly MyLeague[];
  readonly against: readonly MyLeague[];
  /** Over your leagues, which score differently: never a sum. `null` with no number. */
  readonly low: number | null;
  readonly high: number | null;
}

type Part = "starts" | "bench" | "against";
export interface Seen {
  readonly part: Part;
  readonly league: MyLeague;
  readonly player: Held;
}

const SUFFIX = /\s+(jr|sr|ii|iii|iv|v)$/;
/** The clubs the two sites write differently. */
const CLUBS: Readonly<Record<string, string>> = { WSH: "WAS", JAC: "JAX", LA: "LAR" };

const plain = (name: string): string =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9 ]/g, "")
    .trim()
    .replace(SUFFIX, "");

/** Who he is by name, position and club; `null` when one of them is missing. A defense is
 * its club: the sites name it "Kansas City Chiefs" and "Chiefs D/ST". */
function identity({ name, position, team }: Held): string | null {
  if (position === null || team === null) return null;
  const club = CLUBS[team] ?? team;
  return `${position} ${club} ${position === "DEF" ? "" : plain(name)}`;
}

const own = (seen: Seen): string => `${seen.league.platform}:${seen.player.playerId}`;

/** The sightings by man: across sites by identity, unless one site has two who share it. */
export function byMan<S extends Seen>(all: readonly S[]): ReadonlyMap<string, S[]> {
  const ids = new Map<string, Map<Platform, Set<string>>>();
  for (const seen of all) {
    const who = identity(seen.player);
    if (who === null) continue;
    const sites = ids.get(who) ?? new Map<Platform, Set<string>>();
    ids.set(who, sites);
    const mine = sites.get(seen.league.platform) ?? new Set<string>();
    sites.set(seen.league.platform, mine.add(seen.player.playerId));
  }
  const rows = new Map<string, S[]>();
  for (const seen of all) {
    const who = identity(seen.player);
    const sites = who === null ? undefined : ids.get(who);
    const shared = sites !== undefined && [...sites.values()].every((set) => set.size === 1);
    const key = who !== null && shared ? who : own(seen);
    rows.set(key, [...(rows.get(key) ?? []), seen]);
  }
  return rows;
}

function rowOf(key: string, seen: readonly Seen[]): PlayerRow | null {
  const mine = seen.filter((one) => one.part !== "against");
  const [first] = mine;
  if (first === undefined) return null;
  const of = (part: Part): MyLeague[] => [
    ...new Map(
      seen.filter((one) => one.part === part).map((one) => [leagueKey(one.league), one.league]),
    ).values(),
  ];
  const points = there(mine.map((one) => one.player.points));
  return {
    key,
    player: first.player,
    platform: first.league.platform,
    starts: of("starts"),
    bench: of("bench"),
    against: of("against"),
    low: points.length === 0 ? null : Math.min(...points),
    high: points.length === 0 ? null : Math.max(...points),
  };
}

export const leaguesWith = (row: PlayerRow): number => row.starts.length + row.bench.length;

/** Your players, the ones in the most leagues first, then by points. */
export function joinPlayers(rosters: readonly LeagueRoster[]): readonly PlayerRow[] {
  const all = rosters.flatMap((roster) =>
    (["starts", "bench", "against"] as const).flatMap((part) =>
      roster[part].map((player) => ({ part, league: roster.league, player })),
    ),
  );
  const rows = [...byMan(all)].map(([key, seen]) => rowOf(key, seen));
  return there(rows).sort(
    (a, b) =>
      leaguesWith(b) - leaguesWith(a) ||
      (b.high ?? -1) - (a.high ?? -1) ||
      a.player.name.localeCompare(b.player.name),
  );
}

/** Started by you and never against you: at most three, the most leagues first. */
export const cheerFor = (rows: readonly PlayerRow[]): readonly PlayerRow[] =>
  rows
    .filter((row) => row.starts.length > 0 && row.against.length === 0)
    .sort((a, b) => b.starts.length - a.starts.length)
    .slice(0, 3);

export const bothWays = (rows: readonly PlayerRow[]): readonly PlayerRow[] =>
  rows.filter((row) => row.starts.length > 0 && row.against.length > 0);

/** "Starts in 2, bench in 1"; with one league there is nothing to count. */
export function heldText(row: PlayerRow, oneLeague = false): string {
  const starts = row.starts.length;
  if (oneLeague) return starts === 0 ? "On your bench" : "Starting";
  const bench = row.bench.length;
  if (starts === 0) return `Bench in ${bench}`;
  return bench === 0 ? `Starts in ${starts}` : `Starts in ${starts}, bench in ${bench}`;
}

/** "12.4 to 15.1 pts", one number where they agree, "" without one. */
export function pointsText({ low, high }: Pick<PlayerRow, "low" | "high">): string {
  if (low === null || high === null) return "";
  const [from, to] = [low.toFixed(1), high.toFixed(1)];
  return from === to ? `${from} pts` : `${from} to ${to} pts`;
}
