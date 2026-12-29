/**
 * "Your players" (issue #2036): every league's answers joined by player, to say whom you
 * have the most of and whom you also play against. No browser globals here.
 *
 * Sites number players differently, so two leagues' player is one man only where name,
 * position and club all agree. Where one site has two of them that agree, nothing says
 * which is the other site's man, and each stays apart.
 */
import type { LineupOut, LineupPlayerOut, MatchupOut, WaiverPlayer } from "../core/api.gen";
import { outOf } from "./guillotine-week";
import { leagueKey, type MyLeague } from "./all-leagues";
import { shownPoints } from "./counted";
import type { Platform } from "./load";
import { onHisBye, seatStage } from "./seat-game";
import type { Work } from "./this-week";

/** A player as one league names him. */
export interface Who {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  readonly injury: string | null;
}

export interface Held extends Who {
  /** What he has scored this week; `null` before his game. */
  readonly scored: number | null;
  /** The final score expected of him; `null` when the league doesn't say. */
  readonly expected: number | null;
  /** His place in a lineup answer, which knows his game; `null` from an answer without games. */
  readonly seat: LineupPlayerOut | null;
  /** His league's scores are of now, not an older read. */
  readonly current: boolean;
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

const who = ({ playerId, name, position, team, injury }: Who): Who => ({
  playerId,
  name,
  position,
  team,
  injury,
});

const held =
  (current: boolean) =>
  (player: LineupPlayerOut): Held => {
    const scored = player.scored ?? null;
    const expected = scored === null ? shownPoints(player) : player.projected;
    return {
      ...who(player),
      scored,
      // Nothing is expected of a defender we don't rate, or on a bye.
      expected: player.unrated === true || onHisBye(player) ? null : expected,
      seat: player,
      current,
    };
  };

const fromWaivers = (player: WaiverPlayer): Held => ({
  ...who(player),
  scored: null,
  expected:
    player.shown && player.unrated !== true
      ? (player.shown.counted ?? player.shown.projected)
      : null,
  seat: null,
  current: false,
});

const there = <T>(players: readonly (T | null)[]): T[] =>
  players.filter((player): player is T => player !== null);

/** From both lineups of the matchup. */
export function fromMatchup(league: MyLeague, both: MatchupOut): LeagueRoster {
  const as = held(both.current);
  return {
    league,
    starts: there(both.seats.map((seat) => seat.mine)).map(as),
    bench: both.mine.bench.map(as),
    against: there(both.seats.map((seat) => seat.theirs)).map(as),
  };
}

/** Its scores are from before the games it is about (Lineup says "scores from ..."). */
const olderRead = ({ live }: LineupOut): boolean =>
  live?.known === true && (live.unscored || live.ended);

/** A week without an opponent: your own lineup, and your bench from the same answer or, where
 * an older one doesn't say, from the waiver answer. */
export function fromLineup(league: MyLeague, work: Work): LeagueRoster | null {
  const lineup = work.mine;
  if (lineup === null) return null;
  const as = held(!olderRead(lineup));
  const set = lineup.startersKnown ? lineup.setSeats : undefined;
  const best = there(lineup.best.map((seat) => seat.player));
  const starts = set === undefined ? best : there(set.map((seat) => seat.player));
  const started = new Set(starts.map((player) => player.playerId));
  const spare = <P extends Who>(players: readonly P[]): P[] =>
    players.filter((player) => !started.has(player.playerId));
  const bench =
    lineup.bench === undefined
      ? spare(work.theirs?.roster ?? []).map(fromWaivers)
      : spare([...best, ...lineup.bench, ...(lineup.reserve ?? [])]).map(as);
  const noBench = lineup.bench === undefined && work.theirs === null;
  return { league, starts: starts.map(as), bench, against: [], noBench };
}

export interface PlayerRow {
  readonly key: string;
  /** As the league that knows most of his game has him. */
  readonly player: Held;
  readonly platform: Platform;
  readonly starts: readonly MyLeague[];
  readonly bench: readonly MyLeague[];
  readonly against: readonly MyLeague[];
  /** Points over your leagues, which score differently: never a sum. `null` with no number.
   * Once one league has his points, only leagues that do are counted in either. */
  readonly scored: Span | null;
  readonly expected: Span | null;
  /** How far along he is, by the league that knows most of his game. */
  readonly state: State;
}

export interface Span {
  readonly low: number;
  readonly high: number;
}

/** On now; still to play; or done, with nothing more to come (his game is over, or he has
 * none). Rows go in this order. */
export type State = "on" | "ahead" | "done";
const STATES: readonly State[] = ["on", "ahead", "done"];

type Part = "starts" | "bench" | "against";
export interface Seen {
  readonly part: Part;
  readonly league: MyLeague;
  readonly player: Who;
}
interface SeenHeld extends Seen {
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
function identity({ name, position, team }: Who): string | null {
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

/** The leagues' answers can be of different moments: a game begun in one has begun. */
const STAGES = ["before", "locked", "playing", "done"] as const;
const known = ({ seat, current }: Held): number =>
  seat === null ? -1 : STAGES.indexOf(seatStage(seat)) * 2 + (current ? 1 : 0);

function stateOf({ seat, expected }: Held): State {
  if (seat === null) return "ahead";
  const stage = seatStage(seat);
  if (stage === "done" || seat.game?.state === "over") return "done";
  if (stage !== "before") return "on";
  // Ruled out, or on his bye: nothing more is to come.
  return expected === null || expected === 0 ? "done" : "ahead";
}

function spanOf(points: readonly (number | null)[]): Span | null {
  const all = there(points);
  return all.length === 0 ? null : { low: Math.min(...all), high: Math.max(...all) };
}

function rowOf(key: string, seen: readonly SeenHeld[]): PlayerRow | null {
  const mine = seen.filter((one) => one.part !== "against");
  const [first] = mine;
  if (first === undefined) return null;
  const best = mine.reduce((a, b) => (known(b.player) > known(a.player) ? b : a), first);
  const of = (part: Part): MyLeague[] => [
    ...new Map(
      seen.filter((one) => one.part === part).map((one) => [leagueKey(one.league), one.league]),
    ).values(),
  ];
  const players = mine.map((one) => one.player);
  const begun = players.filter((player) => player.scored !== null);
  return {
    key,
    player: best.player,
    platform: best.league.platform,
    starts: of("starts"),
    bench: of("bench"),
    against: of("against"),
    scored: spanOf(begun.map((player) => player.scored)),
    expected: spanOf((begun.length > 0 ? begun : players).map((player) => player.expected)),
    state: stateOf(best.player),
  };
}

export const leaguesWith = (row: PlayerRow): number => row.starts.length + row.bench.length;

const topPoints = (row: PlayerRow): number => (row.scored ?? row.expected)?.high ?? -1;

/** Your players: whoever starts somewhere first, then the ones in the most leagues, then who
 * is on now, still to play and done, then by points. */
export function joinPlayers(rosters: readonly LeagueRoster[]): readonly PlayerRow[] {
  const all = rosters.flatMap((roster) =>
    (["starts", "bench", "against"] as const).flatMap((part) =>
      roster[part].map((player) => ({ part, league: roster.league, player })),
    ),
  );
  const rows = [...byMan(all)].map(([key, seen]) => rowOf(key, seen));
  return there(rows).sort(
    (a, b) =>
      Number(b.starts.length > 0) - Number(a.starts.length > 0) ||
      leaguesWith(b) - leaguesWith(a) ||
      STATES.indexOf(a.state) - STATES.indexOf(b.state) ||
      topPoints(b) - topPoints(a) ||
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

/** "Starts in 2, bench in 1". */
export function heldText(row: PlayerRow): string {
  const starts = row.starts.length;
  const bench = row.bench.length;
  if (starts === 0) return `Bench in ${bench}`;
  return bench === 0 ? `Starts in ${starts}` : `Starts in ${starts}, bench in ${bench}`;
}

/** "12.4 to 15.1", or one number where they agree. */
export function spanText({ low, high }: Span): string {
  const [from, to] = [low.toFixed(1), high.toFixed(1)];
  return from === to ? from : `${from} to ${to}`;
}
