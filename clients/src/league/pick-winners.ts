/**
 * "Pick the winners" on Playoff odds (issue #2071): the table if the games left go the way
 * the person chooses. Arithmetic only, no forecast. Order as the Standings page has it:
 * wins (a tie as half) as a share of games, then points scored.
 */
import type { LuckTeamOut, PlayoffOdds } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { standingsOrder } from "./live-standings";

export interface Pairing {
  readonly week: number;
  readonly a: number;
  readonly b: number;
  /** `a`'s chance to win, as the page has it. */
  readonly chance: number;
}

/** The winner chosen for each game, by {@link keyOf}. */
export type Picks = Readonly<Record<string, number>>;

/** Above this many games not chosen, the ways they can end aren't checked. */
export const CHECKED_GAMES = 12;

export const keyOf = (game: Pick<Pairing, "week" | "a" | "b">): string =>
  `${game.week}:${game.a}:${game.b}`;

/** Each pairing still to play once, in the order of the weeks. */
export function pairings(odds: PlayoffOdds): Pairing[] {
  const found = new Map<string, Pairing>();
  const played = odds.weeks.at(-1) ?? 0;
  for (const row of odds.ahead ?? []) {
    if (row.week <= played) continue;
    const first = row.team < row.opponent;
    const game = {
      week: row.week,
      a: first ? row.team : row.opponent,
      b: first ? row.opponent : row.team,
      chance: first ? row.chance : 1 - row.chance,
    };
    if (!found.has(keyOf(game))) found.set(keyOf(game), game);
  }
  return [...found.values()].sort((x, y) => x.week - y.week || x.a - y.a);
}

/** Whether every regular-season week still to play has its games listed. */
export function allWeeksKnown(odds: PlayoffOdds): boolean {
  const first = odds.weeks[0];
  const played = odds.weeks.at(-1);
  if (first === undefined || played === undefined) return false;
  const listed = new Set((odds.ahead ?? []).map((game) => game.week));
  for (let week = played + 1; week < first + odds.regularWeeks; week++) {
    if (!listed.has(week)) return false;
  }
  return true;
}

export const likelier = (game: Pairing): number => (game.chance >= 0.5 ? game.a : game.b);

/** The table with the chosen results added, in order. */
export function finalTable(
  teams: readonly LuckTeamOut[],
  games: readonly Pairing[],
  picks: Picks,
): LuckTeamOut[] {
  const table = new Map(teams.map((team) => [team.team, team]));
  for (const game of games) {
    const winner = picks[keyOf(game)];
    if (winner !== game.a && winner !== game.b) continue;
    const loser = winner === game.a ? game.b : game.a;
    const won = table.get(winner);
    const lost = table.get(loser);
    if (won === undefined || lost === undefined) continue;
    table.set(winner, { ...won, wins: won.wins + 1 });
    table.set(loser, { ...lost, losses: lost.losses + 1 });
  }
  return standingsOrder([...table.values()]);
}

/** Places gained (lost when negative) against the table as it is now. */
export function movedPlaces(
  now: readonly LuckTeamOut[],
  after: readonly LuckTeamOut[],
): ReadonlyMap<number, number> {
  const before = new Map(standingsOrder(now).map((team, at) => [team.team, at]));
  return new Map(after.map((team, at) => [team.team, (before.get(team.team) ?? at) - at]));
}

const played = (team: LuckTeamOut): number => team.wins + team.losses + team.ties;

const share = (team: LuckTeamOut): number =>
  played(team) === 0 ? 0 : (team.wins + team.ties / 2) / played(team);

export type Verdict =
  | { readonly kind: "in" }
  | { readonly kind: "out" }
  /** Level on wins with `others` teams across the last playoff place. */
  | { readonly kind: "level"; readonly others: number };

/** Where `team` stands in a table: points still to be scored are unknown, so a place that
 * hangs on them is open. */
export function verdict(
  table: readonly LuckTeamOut[],
  team: number,
  places: number,
): Verdict | null {
  const own = table.find((row) => row.team === team);
  if (own === undefined) return null;
  const mine = share(own);
  const above = table.filter((row) => share(row) > mine).length;
  const others = table.filter((row) => row.team !== team && share(row) === mine).length;
  if (above >= places) return { kind: "out" };
  if (above + others < places) return { kind: "in" };
  return { kind: "level", others };
}

export interface Certain {
  readonly in: ReadonlySet<number>;
  readonly out: ReadonlySet<number>;
}

/**
 * Who is in, and who is out, however the games not chosen end (a tie included) and whatever
 * points are scored. `null` with more than {@link CHECKED_GAMES} of them.
 */
export function whateverHappens(
  teams: readonly LuckTeamOut[],
  games: readonly Pairing[],
  picks: Picks,
  places: number,
): Certain | null {
  const at = new Map(teams.map((team, i) => [team.team, i]));
  const open = games.filter((game) => {
    const winner = picks[keyOf(game)];
    return winner !== game.a && winner !== game.b && at.has(game.a) && at.has(game.b);
  });
  if (open.length > CHECKED_GAMES) return null;
  const after = finalTable(teams, games, picks);
  const base = new Map(after.map((team) => [team.team, team]));
  // Twice the wins (a tie is one), and the games each team will have played.
  const halves = teams.map((team) => {
    const row = base.get(team.team) as LuckTeamOut;
    return 2 * row.wins + row.ties;
  });
  const games2 = teams.map((team) => 2 * played(base.get(team.team) as LuckTeamOut));
  const sides = open.map((game) => [at.get(game.a) as number, at.get(game.b) as number] as const);
  for (const [a, b] of sides) {
    games2[a] = (games2[a] as number) + 2;
    games2[b] = (games2[b] as number) + 2;
  }
  const always = teams.map(() => true);
  const never = teams.map(() => true);
  const scores = new Float64Array(teams.length);
  /** The best `places + 1` scores of one ending, best first. */
  const best = new Float64Array(places + 1);
  const judge = (): void => {
    best.fill(-1);
    for (let i = 0; i < scores.length; i++) {
      const score = games2[i] === 0 ? 0 : (halves[i] as number) / (games2[i] as number);
      scores[i] = score;
      let slot = places;
      if (score <= (best[slot] as number)) continue;
      for (; slot > 0 && (best[slot - 1] as number) < score; slot--)
        best[slot] = best[slot - 1] as number;
      best[slot] = score;
    }
    for (let i = 0; i < scores.length; i++) {
      // In: at most `places` teams (itself one) have as much. Out: `places` have more.
      if ((scores[i] as number) <= (best[places] as number)) always[i] = false;
      if ((scores[i] as number) >= (best[places - 1] as number)) never[i] = false;
    }
  };
  const add = (team: number, by: number): void => {
    halves[team] = (halves[team] as number) + by;
  };
  const walk = (i: number): void => {
    const side = sides[i];
    if (side === undefined) {
      judge();
      return;
    }
    const [a, b] = side;
    for (const [forA, forB] of [
      [2, 0],
      [0, 2],
      [1, 1],
    ] as const) {
      add(a, forA);
      add(b, forB);
      walk(i + 1);
      add(a, -forA);
      add(b, -forB);
    }
  };
  walk(0);
  const chosen = (flags: readonly boolean[]): Set<number> =>
    new Set(teams.filter((_, i) => flags[i]).map((team) => team.team));
  return { in: chosen(always), out: chosen(never) };
}

export const PICKS_KEY = "ontheclock.league.picks.v1";

interface Saved {
  readonly season: number;
  readonly picks: Picks;
}

function allSaved(storage: TextStore): Record<string, Saved> {
  try {
    const parsed: unknown = JSON.parse(storage.getItem(PICKS_KEY) ?? "{}");
    return typeof parsed === "object" && parsed !== null ? (parsed as Record<string, Saved>) : {};
  } catch {
    return {};
  }
}

/** The choices kept for this league and season, for games still to play. */
export function loadPicks(
  storage: TextStore,
  league: string,
  season: number,
  games: readonly Pairing[],
): Picks {
  const saved = allSaved(storage)[league];
  if (saved?.season !== season || typeof saved.picks !== "object") return {};
  const kept: Record<string, number> = {};
  for (const game of games) {
    const winner = saved.picks[keyOf(game)];
    if (winner === game.a || winner === game.b) kept[keyOf(game)] = winner;
  }
  return kept;
}

export function savePicks(storage: TextStore, league: string, season: number, picks: Picks): void {
  const others = Object.entries(allSaved(storage)).filter(([id]) => id !== league);
  const own: [string, Saved][] =
    Object.keys(picks).length === 0 ? [] : [[league, { season, picks }]];
  storage.setItem(PICKS_KEY, JSON.stringify(Object.fromEntries([...others, ...own])));
}
