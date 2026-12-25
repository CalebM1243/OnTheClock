/** A made-up 2027 NFL season, built from a fixed seed: 32 teams with one bye each, invented
 * players, weekly projections, results and injuries. No real player or result is in it. */

export const SEASON = 2027;
export const WEEKS = 18;
export type Position = "QB" | "RB" | "WR" | "TE" | "K" | "DEF";

export const TEAMS = (
  "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC " +
  "LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS"
).split(" ");

export interface Player {
  readonly id: string;
  readonly first: string;
  readonly last: string;
  readonly position: Position;
  readonly team: string;
  /** How good he is, in PPR points a game. */
  readonly talent: number;
}

export interface Game {
  readonly week: number;
  readonly home: string;
  readonly away: string;
  /** Kickoff, epoch milliseconds. */
  readonly kickoff: number;
}

export type Stats = Record<string, number>;
export type Injury = "Questionable" | "Out" | "IR";

/** A repeatable random number generator (mulberry32): the same seed, the same season. */
export function random(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
/** Thursday 9 September 2027, the first game (8:20 PM Eastern). */
const OPENING = Date.UTC(2027, 8, 10, 0, 20);
/** Teams on a bye in weeks 5 to 14 (32 in all, an even number each week). */
const BYES = [4, 4, 4, 4, 2, 2, 4, 4, 2, 2];
const ROSTER: readonly (readonly [Position, number, number])[] = [
  // position, players per team, best talent
  ["QB", 1, 22],
  ["RB", 3, 20],
  ["WR", 4, 19],
  ["TE", 1, 15],
  ["K", 1, 10],
  ["DEF", 1, 10],
];
const FIRST_NAMES =
  "Arlo Bram Cyrus Dov Ellis Fenn Gale Hollis Ivo Jarek Kip Lorne Milo Nico Orrin Pax Quill Rhett Soren Teo Ulric Vance Wim Yale Zeb".split(
    " ",
  );
const LAST_NAMES =
  "Ashby Birch Calloway Dunmore Eastwick Fairbanks Gorse Harlow Ingram Jessup Kestrel Larkin Mabry Norwood Oakes Pemberton Quarles Rourke Sable Thatch Underhill Voss Wetherby Yarrow".split(
    " ",
  );

function shuffled<T>(items: readonly T[], next: () => number): T[] {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(next() * (i + 1));
    [out[i], out[j]] = [out[j] as T, out[i] as T];
  }
  return out;
}

function makePlayers(next: () => number): Player[] {
  const players: Player[] = [];
  let id = 9000;
  let name = 0;
  for (const [position, each, best] of ROSTER) {
    for (let depth = 0; depth < each; depth++) {
      for (const team of TEAMS) {
        const talent = best * (1 - 0.25 * depth) * (0.55 + 0.45 * next());
        const defense = position === "DEF";
        const first = defense ? team : (FIRST_NAMES[name % FIRST_NAMES.length] as string);
        const last = defense
          ? "Defense"
          : (LAST_NAMES[
              (name * 7 + Math.floor(name / FIRST_NAMES.length)) % LAST_NAMES.length
            ] as string);
        players.push({ id: defense ? team : String(id++), first, last, position, team, talent });
        name++;
      }
    }
  }
  return players;
}

function makeGames(next: () => number): Game[] {
  const resting = shuffled(TEAMS, next);
  const games: Game[] = [];
  let at = 0;
  for (let week = 1; week <= WEEKS; week++) {
    const count = week >= 5 && week <= 14 ? (BYES[week - 5] ?? 0) : 0;
    const off = new Set(resting.slice(at, at + count));
    at += count;
    const playing = shuffled(
      TEAMS.filter((team) => !off.has(team)),
      next,
    );
    const thursday = OPENING + (week - 1) * 7 * DAY;
    for (let i = 0; i + 1 < playing.length; i += 2) {
      // One Thursday night, one Monday night, the rest Sunday at 1 PM Eastern.
      const last = i + 3 > playing.length;
      const kickoff =
        i === 0
          ? thursday
          : last
            ? thursday + 4 * DAY
            : thursday + 3 * DAY - 7 * HOUR - 20 * 60_000;
      games.push({ week, home: playing[i] as string, away: playing[i + 1] as string, kickoff });
    }
  }
  return games;
}

export interface InjuryEvent {
  readonly from: number;
  readonly status: Injury | null;
}

export interface Nfl {
  readonly players: ReadonlyMap<string, Player>;
  readonly games: readonly Game[];
  /** The team's kickoff that week; `null` on its bye. */
  kickoff(team: string, week: number): number | null;
  injury(player: Player, at: number): Injury | null;
  /** When news about the player last changed, or `null`. */
  newsAt(player: Player, at: number): number | null;
  /** What Sleeper projects for the week, as of `at`: nothing on a bye or when ruled out. */
  projection(player: Player, week: number, at: number): Stats | null;
  /** What he did, as far as the game has been played at `at`. */
  result(player: Player, week: number, at: number): Stats | null;
  /** Totals of the whole season's projections, for the draft. */
  seasonProjection(player: Player): Stats;
}

/** Points of a stat line under Sleeper's standard scoring, plus `ppr` per catch. */
export function points(stats: Stats, ppr: number): number {
  const weights: Stats = {
    pass_yd: 0.04,
    pass_td: 4,
    pass_int: -1,
    rush_yd: 0.1,
    rush_td: 6,
    rec_yd: 0.1,
    rec_td: 6,
    fum_lost: -2,
    fgm_30_39: 3,
    xpm: 1,
    sack: 1,
    int: 2,
    pts_allow_14_20: 1,
  };
  let total = (stats.rec ?? 0) * ppr;
  for (const [key, weight] of Object.entries(weights)) total += (stats[key] ?? 0) * weight;
  return Math.round(total * 100) / 100;
}

/** A stat line worth about `value` PPR points for the position. */
function line(position: Position, value: number): Stats {
  const n = (x: number) => Math.round(x * 100) / 100;
  const shapes: Record<Position, Stats> = {
    QB: {
      pass_yd: n(value * 11),
      pass_td: n(value * 0.085),
      pass_int: n(value * 0.03),
      rush_yd: n(value * 1),
    },
    RB: {
      rush_yd: n(value * 3.5),
      rush_td: n(value * 0.04),
      rec: n(value * 0.18),
      rec_yd: n(value * 1.4),
    },
    WR: { rec: n(value * 0.3), rec_yd: n(value * 4), rec_td: n(value * 0.035) },
    TE: { rec: n(value * 0.34), rec_yd: n(value * 3.6), rec_td: n(value * 0.04) },
    K: { fgm_30_39: n(value * 0.22), xpm: n(value * 0.34) },
    DEF: { sack: n(value * 0.25), int: n(value * 0.1), pts_allow_14_20: n(value * 0.55) },
  };
  const stats = shapes[position];
  return {
    ...stats,
    gp: 1,
    pts_std: points(stats, 0),
    pts_half_ppr: points(stats, 0.5),
    pts_ppr: points(stats, 1),
  };
}

export function makeNfl(seed = 2027): Nfl {
  const next = random(seed);
  const players = new Map(makePlayers(next).map((player) => [player.id, player]));
  const games = makeGames(next);
  const kickoffs = new Map<string, number>();
  for (const game of games) {
    kickoffs.set(`${game.week}:${game.home}`, game.kickoff);
    kickoffs.set(`${game.week}:${game.away}`, game.kickoff);
  }
  const kickoff = (team: string, week: number) => kickoffs.get(`${week}:${team}`) ?? null;

  // Who is hurt when: a few players a week, out for one to three weeks, some for many.
  const events = new Map<string, InjuryEvent[]>();
  const missed = new Set<string>();
  for (const player of players.values()) {
    if (player.position === "K" || player.position === "DEF") continue;
    for (let week = 1; week <= WEEKS; week++) {
      const at = kickoff(player.team, week);
      if (at === null || next() > 0.02) continue;
      const long = next() < 0.2;
      const weeks = long ? 6 : 1 + Math.floor(next() * 3);
      const list = events.get(player.id) ?? [];
      list.push({ from: at - 4 * DAY, status: long ? "IR" : "Questionable" });
      if (!long) list.push({ from: at - 2 * DAY, status: "Out" });
      const back = Math.min(WEEKS, week + weeks - 1);
      for (let w = week; w <= back; w++) missed.add(`${player.id}:${w}`);
      list.push({ from: (kickoff(player.team, back) ?? at) + 2 * DAY, status: null });
      events.set(player.id, list);
      week = back;
    }
  }
  const last = (player: Player, at: number) =>
    (events.get(player.id) ?? []).filter((event) => event.from <= at).at(-1) ?? null;
  const injury = (player: Player, at: number) => last(player, at)?.status ?? null;

  const weekValue = new Map<string, number>();
  const luck = new Map<string, number>();
  for (const player of players.values()) {
    for (let week = 1; week <= WEEKS; week++) {
      weekValue.set(`${player.id}:${week}`, player.talent * (0.85 + 0.3 * next()));
      luck.set(`${player.id}:${week}`, 0.3 + 1.4 * next());
    }
  }

  return {
    players,
    games,
    kickoff,
    injury,
    newsAt: (player, at) => last(player, at)?.from ?? null,
    projection(player, week, at) {
      if (kickoff(player.team, week) === null) return null;
      const status = injury(player, at);
      if (status === "IR" || status === "Out") return { gp: 0 };
      return line(player.position, weekValue.get(`${player.id}:${week}`) ?? 0);
    },
    result(player, week, at) {
      const start = kickoff(player.team, week);
      if (start === null || at < start) return null;
      if (missed.has(`${player.id}:${week}`)) return { gp: 0 };
      const played = Math.min(1, (at - start) / (3.2 * HOUR));
      const value =
        (weekValue.get(`${player.id}:${week}`) ?? 0) * (luck.get(`${player.id}:${week}`) ?? 1);
      return line(player.position, value * played);
    },
    seasonProjection(player) {
      return { ...line(player.position, player.talent * 17), gp: 17 };
    },
  };
}
