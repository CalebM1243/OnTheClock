/** One made-up Sleeper league played over the made-up season: a 12-team PPR snake draft,
 * head-to-head weeks, weekly claims and a few trades by the other managers, and a 6-team
 * playoff. The person's own lineup is whatever `setLineup` last said. */
import { random, WEEKS, type Nfl, type Player, type Position } from "./nfl.ts";

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

export const SLOTS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"] as const;
export type Slot = (typeof SLOTS)[number];
export const BENCH = 6;
export const TEAMS = 12;
export const PLAYOFF_WEEK = 15;
export const LAST_WEEK = 17;
/** Saturday 28 August 2027, 7 PM Chicago. */
export const DRAFT_AT = Date.UTC(2027, 7, 29, 0, 0);
/** The person's seat (0 is the first pick). */
export const MINE = 2;

const FITS: Record<Slot, readonly Position[]> = {
  QB: ["QB"],
  RB: ["RB"],
  WR: ["WR"],
  TE: ["TE"],
  K: ["K"],
  DEF: ["DEF"],
  FLEX: ["RB", "WR", "TE"],
};
const LIMIT: Record<Position, number> = { QB: 2, RB: 6, WR: 7, TE: 2, K: 1, DEF: 1 };
const ROUNDS = SLOTS.length + BENCH;

export interface Move {
  readonly at: number;
  readonly week: number;
  readonly type: "waiver" | "trade";
  /** Player id to team index. */
  readonly adds: Readonly<Record<string, number>>;
  readonly drops: Readonly<Record<string, number>>;
  readonly bid: number;
  readonly teams: readonly number[];
}

export interface Line {
  readonly starters: readonly (string | null)[];
  readonly players: readonly string[];
  readonly points: number;
}

export interface Record_ {
  w: number;
  l: number;
  t: number;
  pf: number;
  pa: number;
}

export type Game = readonly [home: number, away: number];
export type BracketGame = readonly [home: number, away: number | null, winner: number | null];

/** The NFL week the site is in at `at`: it turns on Tuesday at 09:00 UTC. */
export function weekAt(nfl: Nfl, at: number): number {
  let week = 1;
  for (let w = 2; w <= WEEKS + 1; w++) if (at >= rollover(nfl, w)) week = w;
  return week;
}

/** When the site turns to week `week` (2 or later). */
export function rollover(nfl: Nfl, week: number): number {
  const first = firstKickoff(nfl, Math.min(week, WEEKS)) + (week > WEEKS ? 7 * DAY : 0);
  const date = new Date(first);
  const back = (date.getUTCDay() - 2 + 7) % 7;
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate() - back, 9);
}

export function firstKickoff(nfl: Nfl, week: number): number {
  return Math.min(...nfl.games.filter((game) => game.week === week).map((game) => game.kickoff));
}

export class League {
  readonly picks: string[] = [];
  readonly moves: Move[] = [];
  private readonly lineups = new Map<number, readonly (string | null)[]>();
  private readonly board: readonly string[];
  private made = 1;

  readonly nfl: Nfl;
  /** Overall draft order, best first. */
  readonly ranks: ReadonlyMap<string, number>;

  constructor(nfl: Nfl, ranks: ReadonlyMap<string, number>) {
    this.nfl = nfl;
    this.ranks = ranks;
    this.board = [...ranks.keys()].sort((a, b) => (ranks.get(a) ?? 0) - (ranks.get(b) ?? 0));
  }

  player(id: string): Player {
    const player = this.nfl.players.get(id);
    if (player === undefined) throw new Error(`no player ${id}`);
    return player;
  }

  private position(id: string): Position {
    return this.player(id).position;
  }

  teamOfPick(pick: number): number {
    const round = Math.floor(pick / TEAMS);
    const at = pick % TEAMS;
    return round % 2 === 0 ? at : TEAMS - 1 - at;
  }

  drafted(): boolean {
    return this.picks.length === TEAMS * ROUNDS;
  }

  /** The draft happens at once, two hours after it was due, by computer pickers. */
  draftIfDue(at: number): void {
    if (at < DRAFT_AT + 2 * HOUR) return;
    while (!this.drafted()) this.picks.push(this.botPick(this.picks.length));
  }

  private botPick(pick: number): string {
    const team = this.teamOfPick(pick);
    const have = this.picks
      .filter((_, i) => this.teamOfPick(i) === team)
      .map((id) => this.position(id));
    const taken = new Set(this.picks);
    const round = Math.floor(pick / TEAMS);
    const left = ROUNDS - round;
    const need = (["K", "DEF", "QB", "TE"] as const).filter((p) => !have.includes(p));
    const noise = random(1000 + pick);
    const options = this.board
      .filter((id) => !taken.has(id))
      .map((id) => [id, ((this.ranks.get(id) ?? 999) + 2) * (0.85 + 0.3 * noise())] as const)
      .sort((a, b) => a[1] - b[1]);
    const fits = options.find(([id]) => {
      const position = this.position(id);
      if (have.filter((p) => p === position).length >= LIMIT[position]) return false;
      if (left <= need.length && !need.includes(position as "QB")) return false;
      return !(
        (position === "K" || position === "DEF") &&
        round < ROUNDS - 3 &&
        left > need.length
      );
    });
    const choice = fits ?? options[0];
    if (choice === undefined) throw new Error("nobody left to draft");
    return choice[0];
  }

  /** Every team's players at `at`, after the other managers' claims and trades. */
  rosters(at: number): string[][] {
    this.playMoves(at);
    return this.rostersAt(at);
  }

  private rostersAt(at: number): string[][] {
    const rosters = Array.from({ length: TEAMS }, () => [] as string[]);
    this.picks.forEach((id, i) => rosters[this.teamOfPick(i)]?.push(id));
    for (const move of this.moves) {
      if (move.at > at) continue;
      for (const [id, team] of Object.entries(move.drops)) {
        rosters[team] = (rosters[team] ?? []).filter((p) => p !== id);
      }
      for (const [id, team] of Object.entries(move.adds)) rosters[team]?.push(id);
    }
    return rosters;
  }

  /** Once each week's Wednesday claims have passed, make them up. */
  private playMoves(at: number): void {
    while (this.drafted() && this.made < WEEKS - 2) {
      const week = this.made + 1;
      const wednesday = rollover(this.nfl, week) + 23 * HOUR;
      if (at < wednesday) return;
      this.made = week;
      this.playWeek(week, wednesday);
    }
  }

  private playWeek(week: number, at: number): void {
    const rosters = this.rostersAt(at);
    const taken = new Set(rosters.flat());
    const next = random(77 + week);
    const value = (id: string) => this.player(id).talent;
    const free = this.board
      .filter((id) => !taken.has(id) && this.position(id) !== "K")
      .sort((a, b) => value(b) - value(a))
      .slice(0, 25);
    const others = Array.from({ length: TEAMS }, (_, i) => i).filter((i) => i !== MINE);
    const pickOne = <T>(items: T[]): T =>
      items.splice(Math.floor(next() * items.length), 1)[0] as T;
    for (let claim = 0; claim < 4; claim++) {
      const team = pickOne(others);
      const add = free.length === 0 ? undefined : pickOne(free);
      const roster = rosters[team] ?? [];
      const same = roster.filter(
        (id) => add !== undefined && this.position(id) === this.position(add),
      );
      const drop = same.sort((a, b) => value(a) - value(b))[0];
      if (add === undefined || drop === undefined) continue;
      rosters[team] = [...roster.filter((id) => id !== drop), add];
      this.moves.push({
        at,
        week,
        type: "waiver",
        adds: { [add]: team },
        drops: { [drop]: team },
        bid: Math.floor(next() * 19),
        teams: [team],
      });
    }
    if (week === 4 || week === 7 || week === 10) this.trade(week, at + 9 * HOUR, rosters, next);
  }

  private trade(week: number, at: number, rosters: string[][], next: () => number): void {
    const best = (team: number, position: Position) =>
      (rosters[team] ?? [])
        .filter((id) => this.position(id) === position)
        .sort((a, b) => this.player(b).talent - this.player(a).talent);
    // The first two seats; the person has the third.
    const a = 0;
    const b = 4 + Math.floor(next() * (TEAMS - 4));
    const give = best(a, "RB")[1];
    const get = best(b, "WR")[1];
    if (give === undefined || get === undefined) return;
    this.moves.push({
      at,
      week,
      type: "trade",
      adds: { [give]: b, [get]: a },
      drops: { [give]: a, [get]: b },
      bid: 0,
      teams: [a, b],
    });
  }

  setLineup(week: number, starters: readonly (string | null)[]): void {
    this.lineups.set(week, starters);
  }

  private bestLineup(players: readonly string[], week: number, at: number): (string | null)[] {
    const worth = (id: string) => this.nfl.projection(this.player(id), week, at)?.pts_ppr ?? 0;
    const sorted = [...players].sort((a, b) => worth(b) - worth(a));
    const lineup: (string | null)[] = SLOTS.map(() => null);
    const open = SLOTS.map((_, i) => i).sort(
      (a, b) => FITS[SLOTS[a] as Slot].length - FITS[SLOTS[b] as Slot].length,
    );
    for (const i of open) {
      lineup[i] =
        sorted.find(
          (id) => !lineup.includes(id) && FITS[SLOTS[i] as Slot].includes(this.position(id)),
        ) ?? null;
    }
    return lineup;
  }

  /** The others start their best projected players; the person, what they last set. */
  private starters(team: number, week: number, roster: string[], at: number): (string | null)[] {
    if (team !== MINE)
      return this.bestLineup(roster, week, Math.min(at, firstKickoff(this.nfl, week)));
    for (let w = week; w >= 1; w--) {
      const set = this.lineups.get(w);
      if (set !== undefined)
        return set.map((id) => (id !== null && roster.includes(id) ? id : null));
    }
    return this.bestLineup(roster, week, firstKickoff(this.nfl, week));
  }

  /** Each team's starters and points in week `week`, as of `at`. */
  table(week: number, at: number): Line[] {
    const until = Math.min(at, rollover(this.nfl, week + 1));
    return this.rosters(until).map((players, team) => {
      const starters = this.starters(team, week, players, until);
      const points = starters.reduce(
        (sum, id) => sum + (id === null ? 0 : this.scored(id, week, until)),
        0,
      );
      return { starters, players, points: Math.round(points * 100) / 100 };
    });
  }

  scored(id: string, week: number, at: number): number {
    return this.nfl.result(this.player(id), week, at)?.pts_ppr ?? 0;
  }

  /** Round-robin pairs for a regular week. */
  pairs(week: number): Game[] {
    const rest = Array.from({ length: TEAMS - 1 }, (_, i) => i + 1);
    const shift = (week - 1) % (TEAMS - 1);
    const order = [0, ...rest.slice(shift), ...rest.slice(0, shift)];
    return Array.from({ length: TEAMS / 2 }, (_, i) => [
      order[i] as number,
      order[TEAMS - 1 - i] as number,
    ]);
  }

  standings(at: number): Record_[] {
    const records = Array.from({ length: TEAMS }, (): Record_ => ({
      w: 0,
      l: 0,
      t: 0,
      pf: 0,
      pa: 0,
    }));
    const done = this.drafted() ? Math.min(weekAt(this.nfl, at), PLAYOFF_WEEK) : 1;
    for (let week = 1; week < done; week++) {
      const table = this.table(week, at);
      for (const [a, b] of this.pairs(week)) {
        for (const [x, y] of [
          [a, b],
          [b, a],
        ] as const) {
          const record = records[x] as Record_;
          const mine = table[x]?.points ?? 0;
          const theirs = table[y]?.points ?? 0;
          record[mine > theirs ? "w" : mine < theirs ? "l" : "t"] += 1;
          record.pf += mine;
          record.pa += theirs;
        }
      }
    }
    return records;
  }

  private seeds(at: number): number[] {
    const records = this.standings(at);
    return records
      .map((record, team) => ({ record, team }))
      .sort((a, b) => b.record.w - a.record.w || b.record.pf - a.record.pf)
      .map((entry) => entry.team);
  }

  /** The playoff rounds so far; no reseeding. */
  bracket(at: number): BracketGame[][] {
    const now = weekAt(this.nfl, at);
    if (!this.drafted() || now < PLAYOFF_WEEK) return [];
    const seed = this.seeds(at).slice(0, 6) as [number, number, number, number, number, number];
    let round: (readonly [number, number | null])[] = [
      [seed[0], null],
      [seed[3], seed[4]],
      [seed[1], null],
      [seed[2], seed[5]],
    ];
    const rounds: BracketGame[][] = [];
    for (let week = PLAYOFF_WEEK; round.length > 0; week++) {
      const games = round.map(([a, b]): BracketGame => {
        if (b === null) return [a, null, a];
        if (now <= week) return [a, b, null];
        const table = this.table(week, at);
        return [a, b, (table[a]?.points ?? 0) >= (table[b]?.points ?? 0) ? a : b];
      });
      rounds.push(games);
      if (games.length === 1 || games.some(([, , winner]) => winner === null)) break;
      const winners = games.map(([, , winner]) => winner as number);
      round = Array.from({ length: winners.length / 2 }, (_, i) => [
        winners[2 * i] as number,
        winners[2 * i + 1] as number,
      ]);
    }
    return rounds;
  }

  /** The week's games: regular pairs, or the bracket first and the rest paired in order. */
  games(week: number, at: number): { a: number; b: number | null }[] {
    if (week < PLAYOFF_WEEK) return this.pairs(week).map(([a, b]) => ({ a, b }));
    const round = this.bracket(at)[week - PLAYOFF_WEEK];
    if (round === undefined || weekAt(this.nfl, at) < week) return [];
    const games = round.map(([a, b]) => ({ a, b }));
    const used = new Set(games.flatMap((game) => [game.a, game.b]));
    const rest = this.seeds(at).filter((team) => !used.has(team));
    for (let i = 0; i + 1 < rest.length; i += 2)
      games.push({ a: rest[i] as number, b: rest[i + 1] as number });
    return games;
  }
}
