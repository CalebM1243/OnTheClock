/** Where a player of the best lineup is in his week, for his row: when he plays, that he is
 * playing, or that he is done. */
import type { LineupOut, LineupPlayerOut } from "../core/api.gen";
import { shownPoints } from "./counted";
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

/** His team has no game this week. No kickoff alone may only mean that the schedule is not
 * in, so he must be projected for nothing too. */
export const onHisBye = (player: LineupPlayerOut): boolean =>
  player.team !== null &&
  typeof player.kickoff !== "string" &&
  shownPoints(player) === 0 &&
  seatStage(player) === "before";

/** The statuses of a player who sits a game out, as ESPN and Sleeper name them. */
export const SITS = new Set(["Out", "IR", "PUP", "Sus"]);

/** Done, with no points and ruled out: he sat it out. One ruled out only after he scored did
 * play, and so did a healthy one who never touched the ball. */
export function satOut(player: LineupPlayerOut): boolean {
  const none = seatStage(player) === "done" && player.scored === 0;
  return none && player.injury !== null && SITS.has(player.injury);
}

/** `seatWhen` for a row with no score of the real game beside it: one who sat out is said
 * to have, since "final" could be read while his club still plays. */
export const rowWhen = (player: LineupPlayerOut, current: boolean): string =>
  satOut(player) ? "didn't play" : seatWhen(player, current);

/** What stands after his opponent: "Sun 3:05 PM", then "playing" and "final" (or that a
 * defender didn't play); "" when the
 * schedule isn't known. `current` is false while the scores are an older read, which can't
 * say who plays now. */
export function seatWhen(player: LineupPlayerOut, current: boolean): string {
  // A defender whose club we couldn't read: his game isn't known.
  if (player.unrated === true && player.team === null) return "";
  const stage = seatStage(player);
  if (stage === "before") {
    return typeof player.kickoff === "string" ? dayAndTime(player.kickoff) : "";
  }
  // One sitting out has nothing left, but his club's game may not be over yet. A defender
  // we don't rate has no other word for it.
  if (stage === "done") {
    if (!satOut(player)) return "final";
    if (player.game?.state === "on") return "";
    return player.unrated === true ? "didn't play" : "final";
  }
  return stage === "playing" && current ? "playing" : "locked";
}

/** The best lineup's seats without a defender's: we don't rate defenders, so there is no
 * name, number or game for one. */
export const ratedSeats = (best: LineupOut["best"]): LineupOut["best"] =>
  best.filter(
    ({ player, slot }) => (player?.position ?? null) !== null || !DEFENDER_SLOTS.includes(slot),
  );
