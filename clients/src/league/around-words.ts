/** What a score in "Around the league" says, for the full list and the score cards. */
import type { LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { percent } from "../core/format";

export const score = (points: number | null): string => (points === null ? "–" : points.toFixed(1));

/** "3 left", "Done", or nothing where a starter's game isn't known. */
export function leftText(side: TeamScoreOut): string | null {
  if (side.left === null) return null;
  return side.left === 0 ? "Done" : `${side.left} left`;
}

/** The winner's number once nobody on either side is left to play, else null. */
export function winnerOf(game: LeagueGameOut): number | null {
  const { first: a, second: b } = game;
  if (a.left !== 0 || b.left !== 0 || a.points === null || b.points === null) return null;
  if (Math.abs(a.points - b.points) < 0.005) return null;
  return Number((a.points > b.points ? a : b).teamId);
}

/** Who is likelier to win a game still open and where the scores are headed, the likelier
 * side first; null once it is decided, and where the server gave no forecast. */
export function callOf(game: LeagueGameOut): { lead: string | null; rest: string } | null {
  const { first: a, second: b } = game;
  const [chance, mine, theirs] = [a.chance ?? null, a.projected ?? null, b.projected ?? null];
  if (chance === null || mine === null || theirs === null) return null;
  if ((a.left === 0 && b.left === 0) || chance <= 0 || chance >= 1) return null;
  const ahead = chance >= 0.5;
  const ends = ahead ? [mine, theirs] : [theirs, mine];
  const rest = `projected ${ends.map((points) => points.toFixed(1)).join(" to ")}`;
  if (Math.abs(chance - 0.5) < 0.005) return { lead: null, rest: `Even, ${rest}` };
  return {
    lead: (ahead ? a : b).name,
    rest: `${percent(ahead ? chance : 1 - chance)} to win, ${rest}`,
  };
}

/** A side's chance to win, for its meter: null once nobody is left to play, and where the
 * server gave no forecast. A game all but decided keeps it, shown as ">99%" and "<1%". */
export function chanceOf(game: LeagueGameOut, side: TeamScoreOut): number | null {
  const { first: a, second: b } = game;
  const chance = side.chance ?? null;
  if (chance === null || (a.left === 0 && b.left === 0)) return null;
  return Math.min(0.999, Math.max(0.001, chance));
}

/** Where a game stands, over its two teams: null where the players left aren't known. */
export function stateOf(game: LeagueGameOut, before: boolean): string | null {
  const { first: a, second: b } = game;
  if (before) return "Projected";
  if (a.left === null || b.left === null) return null;
  const left = a.left + b.left;
  return left === 0 ? "Final" : `${left} left to play`;
}
