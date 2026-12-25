/** Where a player of the best lineup is in his week, for his row: when he plays, that he is
 * playing, or that he is done. */
import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { DEFENDER_SLOTS } from "../core/idp";
import { dayAndTime } from "./move-row";

/** "done" and "playing" have points; "locked": his game has started, and no points are in. */
export type SeatStage = "before" | "locked" | "playing" | "done";

export function seatStage(player: LineupPlayerOut): SeatStage {
  if (typeof player.scored !== "number") return player.locked === true ? "locked" : "before";
  // A defender we don't rate has no likely scores: the answer says when his game is over.
  if (player.unrated === true) return player.finished === true ? "done" : "playing";
  // The likely scores close up on his points once nothing of his game is left.
  return player.low === player.high ? "done" : "playing";
}

/** A player we have no numbers for (`unrated`, a defender in a Sleeper league): before he has
 * points there is no number to show. */
export const notRated = (player: LineupPlayerOut): boolean =>
  player.unrated === true && typeof player.scored !== "number";

/** The statuses of a defender who sat his finished game out, if he has no points from it. */
const SAT = new Set(["Out", "IR", "PUP", "Sus"]);

/** What stands after his opponent: "Sun 3:05 PM", then "playing" and "final" (or that a
 * defender didn't play); "" when the schedule isn't known. `current` is false while the scores are an older read, which can't
 * say who plays now. */
export function seatWhen(player: LineupPlayerOut, current: boolean): string {
  // A defender whose club we couldn't read: his game isn't known.
  if (player.unrated === true && player.team === null) return "";
  const stage = seatStage(player);
  if (stage === "before") {
    return typeof player.kickoff === "string" ? dayAndTime(player.kickoff) : "";
  }
  if (stage === "done") {
    const sat = player.unrated === true && player.scored === 0 && SAT.has(player.injury ?? "");
    return sat ? "didn't play" : "final";
  }
  return stage === "playing" && current ? "playing" : "locked";
}

/** The best lineup's seats without a defender's: we don't rate defenders, so there is no
 * name, number or game for one. */
export const ratedSeats = (best: LineupOut["best"]): LineupOut["best"] =>
  best.filter(
    ({ player, slot }) => (player?.position ?? null) !== null || !DEFENDER_SLOTS.includes(slot),
  );
