/**
 * How often a player has given a good week (issue #2077): counts over the games he played
 * this season, in the league's points. It looks back only; nothing here says anything
 * about next week.
 */
import type { PlayerGame } from "../core/api.gen";

export interface SteadyLevel {
  readonly at: number;
  /** How many of his games reached it. */
  readonly reached: number;
}

export interface SteadyGame {
  readonly week: number;
  readonly points: number;
}

export interface Steady {
  /** The games he played, week 1 first. */
  readonly games: readonly SteadyGame[];
  /** Weeks he didn't play, byes aside. */
  readonly missed: number;
  readonly levels: readonly SteadyLevel[];
  /** The level the sentence is about. */
  readonly headline: SteadyLevel;
  readonly middle: number;
  readonly best: number;
  readonly worst: number;
  /** His games without the highest and lowest quarter; `null` with fewer than four. */
  readonly usually: readonly [number, number] | null;
  /** "10 or more in 11 of 14 games. Usually between 8 and 17."; `null` with fewer than four. */
  readonly sentence: string | null;
}

const FEWEST = 4;
const STEP = 5;

function standard(position: string | null | undefined): readonly number[] {
  if (position === "QB") return [15, 20, 25];
  if (position === "K" || position === "DEF") return [5, 10, 15];
  return [10, 15, 20];
}

const reachedBy = (points: readonly number[], at: number): number =>
  points.filter((value) => value >= at).length;

/** Some games reached it and some didn't. */
const splits = (points: readonly number[], at: number): boolean => {
  const reached = reachedBy(points, at);
  return reached > 0 && reached < points.length;
};

/** The multiple of five nearest `to` that splits the games; `null` when none does. */
function nearestSplit(points: readonly number[], to: number): number | null {
  const lowest = Math.floor(Math.min(...points) / STEP) * STEP;
  const highest = Math.ceil(Math.max(...points) / STEP) * STEP;
  let found: number | null = null;
  // Upwards, and only a strictly nearer one replaces: of two as near, the lower.
  for (let at = lowest; at <= highest; at += STEP) {
    if (splits(points, at) && (found === null || Math.abs(at - to) < Math.abs(found - to)))
      found = at;
  }
  return found;
}

/**
 * The levels to count `points` against: the position's own, unless the league scores so
 * high or low that none of them splits the games, then the nearest five that does.
 */
function levelsFor(points: readonly number[], position: string | null | undefined): number[] {
  const usual = standard(position);
  if (usual.some((at) => splits(points, at))) return [...usual];
  const other = nearestSplit(points, usual[0] ?? 0);
  return other === null ? [...usual] : [other];
}

/** The level a sentence is about: the lowest that splits the games, else the lowest. */
const headlineOf = (points: readonly number[], levels: readonly number[]): number =>
  levels.find((at) => splits(points, at)) ?? levels[0] ?? 0;

/** "in 11 of 14 games", "in all 14 games", "in none of 14 games". */
function outOf(reached: number, games: number): string {
  const word = games === 1 ? "game" : "games";
  if (reached === 0) return `in none of ${games} ${word}`;
  if (reached === games && games > 1) return `in all ${games} ${word}`;
  return `in ${reached} of ${games} ${word}`;
}

export function levelWords(level: SteadyLevel, games: number): string {
  return `${level.at} or more ${outOf(level.reached, games)}`;
}

function between([low, high]: readonly [number, number]): string {
  const [from, to] = [Math.round(low), Math.round(high)];
  return from === to ? `Usually around ${from}.` : `Usually between ${from} and ${to}.`;
}

export function missedWords(missed: number): string | null {
  if (missed === 0) return null;
  return missed === 1 ? "Missed 1 game." : `Missed ${missed} games.`;
}

function middleOf(sorted: readonly number[]): number {
  const half = Math.floor(sorted.length / 2);
  const high = sorted[half] ?? 0;
  return sorted.length % 2 === 1 ? high : ((sorted[half - 1] ?? 0) + high) / 2;
}

function usuallyOf(sorted: readonly number[]): [number, number] | null {
  if (sorted.length < FEWEST) return null;
  const drop = Math.floor(sorted.length / 4);
  return [sorted[drop] ?? 0, sorted[sorted.length - 1 - drop] ?? 0];
}

const playedIn = (games: readonly PlayerGame[]): SteadyGame[] =>
  games.flatMap((game) => (game.points === null ? [] : [{ week: game.week, points: game.points }]));

/** `null` before his first game. */
export function steady(
  games: readonly PlayerGame[],
  position: string | null | undefined,
): Steady | null {
  const played = playedIn(games);
  if (played.length === 0) return null;
  const points = played.map((game) => game.points);
  const sorted = [...points].sort((a, b) => a - b);
  const levels = levelsFor(points, position).map((at) => ({ at, reached: reachedBy(points, at) }));
  const first = headlineOf(
    points,
    levels.map((level) => level.at),
  );
  const headline = levels.find((level) => level.at === first) ?? { at: first, reached: 0 };
  const usually = usuallyOf(sorted);
  return {
    games: played,
    missed: games.filter((game) => game.points === null && !game.bye).length,
    levels,
    headline,
    middle: middleOf(sorted),
    best: sorted[sorted.length - 1] ?? 0,
    worst: sorted[0] ?? 0,
    usually,
    sentence:
      usually === null ? null : `${levelWords(headline, played.length)}. ${between(usually)}`,
  };
}

export interface SteadyPair {
  /** The ends of the line both strips are drawn on: 0 or below, up to the best of either. */
  readonly scale: readonly [number, number];
  /** "10 or more: 11 of 14, 7 of 14." */
  readonly words: string;
}

/** Two players on one scale and one level, for Compare. */
export function steadyPair(
  a: Steady,
  b: Steady,
  positions: readonly [string | null | undefined, string | null | undefined],
): SteadyPair {
  const pointsOf = (one: Steady): number[] => one.games.map((game) => game.points);
  const [mine, theirs] = [pointsOf(a), pointsOf(b)];
  const both = [...mine, ...theirs];
  // Two positions with different levels: the lower ones say more about both.
  const [first, second] = positions;
  const lower = (standard(first)[0] ?? 0) <= (standard(second)[0] ?? 0) ? first : second;
  const at = headlineOf(both, levelsFor(both, lower));
  return {
    scale: [Math.min(0, ...both), Math.max(...both)],
    words: `${at} or more: ${reachedBy(mine, at)} of ${mine.length}, ${reachedBy(theirs, at)} of ${theirs.length}.`,
  };
}
