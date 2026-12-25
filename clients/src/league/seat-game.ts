/** Where a player of the best lineup is in his week, for his row: when he plays, that he is
 * playing, or that he is done. */
import type { LineupPlayerOut } from "../core/api.gen";
import { dayAndTime } from "./move-row";

/** "done" and "playing" have points; "locked": his game has started, and no points are in. */
export type SeatStage = "before" | "locked" | "playing" | "done";

export function seatStage(player: LineupPlayerOut): SeatStage {
  if (typeof player.scored !== "number") return player.locked === true ? "locked" : "before";
  // The likely scores close up on his points once nothing of his game is left.
  return player.low === player.high ? "done" : "playing";
}

/** The statuses of a player who sits a game out, as ESPN and Sleeper name them. */
const SITS = new Set(["Out", "IR", "PUP", "Sus"]);

/** Done, with no points and ruled out: he sat it out. One ruled out only after he scored did
 * play, and so did a healthy one who never touched the ball. */
export function satOut(player: LineupPlayerOut): boolean {
  const none = seatStage(player) === "done" && player.scored === 0;
  return none && player.injury !== null && SITS.has(player.injury);
}

/** What stands after his opponent: "Sun 3:05 PM", then "playing" and "final"; "" when the
 * schedule isn't known. `current` is false while the scores are an older read, which can't
 * say who plays now. */
export function seatWhen(player: LineupPlayerOut, current: boolean): string {
  const stage = seatStage(player);
  if (stage === "before") {
    return typeof player.kickoff === "string" ? dayAndTime(player.kickoff) : "";
  }
  if (stage === "done") return "final";
  return stage === "playing" && current ? "playing" : "locked";
}
