/** The page's sentences and numbers. */
import type { PoolClubOut, PoolPlayerOut } from "../core/api.gen";
import { percent } from "../core/format";

export const POSITIONS = ["All", "QB", "RB", "WR", "TE", "K", "DEF"] as const;
export type Position = (typeof POSITIONS)[number];

export const ASSUMES =
  "Our estimate. It assumes a player in your pool counts every playoff game his club plays. " +
  "A player's number is his average over his last eight games this season, times the games " +
  "his club is expected to have left. The chances come from this season's betting lines.";

export const WAITING = "The pool opens after week 18, once the first playoff games are set.";

export function playerLine(player: PoolPlayerOut): string {
  if (player.out) return `${player.team} · out of the playoffs`;
  return (
    `${player.team} · ${player.perGame.toFixed(1)} a game · ` +
    `${player.gamesLeft.toFixed(1)} games · in the final ${percent(player.final)}`
  );
}

export function clubLine(club: PoolClubOut): string {
  if (club.out) return "out";
  if (club.champion === 1 && club.gamesLeft === 0) return "won it";
  return `final ${percent(club.superBowl)} · wins it ${percent(club.champion)}`;
}

/** The best player still free at each position, in the page's order. */
export function bestLeft(
  players: readonly PoolPlayerOut[],
  taken: ReadonlySet<string>,
): readonly PoolPlayerOut[] {
  return POSITIONS.slice(1).flatMap((position) => {
    const best = players.find(
      (p) => p.position === position && !taken.has(p.playerId) && p.expected > 0,
    );
    return best === undefined ? [] : [best];
  });
}
