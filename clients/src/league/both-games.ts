/** Every game of the week that Both lineups can step through (issue #2005): my own first,
 * then the others as "Around the league" lists them. They came with the lineup, so listing
 * them asks for nothing. */
import type { LeagueGameOut, LineupOut } from "../core/api.gen";
import { hasBoth } from "./both";

export interface Step {
  /** The team the game is read by; `null`: my own. */
  readonly team: string | null;
  readonly game: LeagueGameOut | null;
}

const isMine = (game: LeagueGameOut, mine: string | undefined): boolean =>
  game.first.teamId === mine || game.second.teamId === mine;

export function stepsOf(lineup: LineupOut): readonly Step[] {
  const games = lineup.around?.games ?? [];
  const own: readonly Step[] = hasBoth(lineup) ? [{ team: null, game: null }] : [];
  const others = games
    .filter((game) => !isMine(game, lineup.teamId))
    .map((game) => ({ team: game.first.teamId, game }));
  return [...own, ...others];
}

/** The game of `team` when it is one of the others'; `null` for my own, or one not listed. */
export function rivalGame(
  lineup: LineupOut,
  team: string | null,
): { readonly team: string; readonly game: LeagueGameOut } | null {
  const found = stepsOf(lineup).find((step) => step.team !== null && step.team === team);
  return found?.team && found.game ? { team: found.team, game: found.game } : null;
}
