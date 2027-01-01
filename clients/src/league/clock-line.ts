/** His club's real game in words. On its own, so the player view carries nothing else of
 * the Lineup tab. */
import type { PlayerGameOut } from "../core/api.gen";
import type { SeatStage } from "./seat-game";

/** A score older than this says nothing about the game now. */
export const CLOCK_KEPT_MS = 180_000;

/** His club's real game, as a row says it: "PHI 17-10 TB", then "Q3 4:12" or "final". */
export interface ClockLine {
  readonly score: string;
  readonly time: string;
  /** The game is on. */
  readonly live: boolean;
}

/** Null without a score read just now, and whenever the page says something of him that the
 * score would contradict: an older read of a game still on, or one that hasn't begun. */
export function clockLine(
  team: string | null,
  game: PlayerGameOut | undefined,
  stage: SeatStage,
  current: boolean,
): ClockLine | null {
  if (team === null || game === undefined) return null;
  if (!(Date.now() - Date.parse(game.asOf) <= CLOCK_KEPT_MS)) return null;
  const score = `${team} ${game.points}-${game.against} ${game.opponent}`;
  if (game.state === "over") {
    const fits = current ? stage !== "before" : stage === "done";
    return fits ? { score, time: "final", live: false } : null;
  }
  if (!current || stage === "before" || stage === "done" || game.time === null) return null;
  return { score, time: game.time, live: true };
}
