/**
 * A spot nobody on the bench fits, as one whole move (issue #3074): who comes in, as
 * still-free.ts finds him, and who goes. This week, Lineup and Waivers all read it here, so
 * they can't name different people. It names a drop only where it is plainly safe.
 */
import type {
  FreePlayerOut,
  FreePlayersAnswer,
  LineupHoleOut,
  WaiverAdvice,
} from "../core/api.gen";
import { stillFreeLine, type StillFreeLine } from "./still-free";

export const DROP_UNPLAYED = "Drop someone who has not played yet.";

/** Spots whose player is replaced week by week: one who sits out may be let go. */
const STREAMED: ReadonlySet<string> = new Set(["K", "DEF"]);

export interface SpotMove {
  readonly line: StillFreeLine;
  /** Who makes room for him, in a sentence; `null` when nobody has to. */
  readonly drop: string | null;
}

/** `null` outside the week's games, as {@link stillFreeLine}. */
export function spotMove(
  hole: LineupHoleOut,
  answer: FreePlayersAnswer,
  advice: WaiverAdvice | null,
): SpotMove | null {
  const line = stillFreeLine(answer, hole.slot);
  if (line === null) return null;
  return { line, drop: line.best === null ? null : whoGoes(hole, line.best, advice) };
}

function whoGoes(
  hole: LineupHoleOut,
  best: FreePlayerOut,
  advice: WaiverAdvice | null,
): string | null {
  // A number with nobody to move means the roster has an open place.
  if (best.drop === null && best.toIr === null && best.gain !== null) return null;
  if (best.toIr !== null) return `First move ${best.toIr.name} to injured reserve.`;
  const why = whyHeSits(hole);
  if (hole.player === null || why === null || !maySpare(hole, best, advice)) return DROP_UNPLAYED;
  return `Drop ${hole.player.name}: he is ${why}.`;
}

/** "on a bye" or "out"; `null` for any other reason the spot scores nothing. */
function whyHeSits(hole: LineupHoleOut): "on a bye" | "out" | null {
  if (hole.onBye === true) return "on a bye";
  // An older answer kept on the device may lack the reason.
  const why: string | undefined = hole.reason;
  if (!why || why === "empty" || why === "no game or no points projected") return null;
  return "out";
}

/** Whether the player leaving the spot can be the one named: he isn't locked, he is a kicker
 * or a defense (or the one the free players' list would drop anyway: a star on a bye is never
 * told to go), and no listed pickup already drops him. */
function maySpare(hole: LineupHoleOut, best: FreePlayerOut, advice: WaiverAdvice | null): boolean {
  const player = hole.player;
  if (player === null || player.locked === true) return false;
  const id = player.playerId;
  if (!STREAMED.has(player.position ?? "") && best.drop?.playerId !== id) return false;
  const listed = [...(advice?.moves ?? []), ...(advice?.streams ?? [])];
  return !listed.some((move) => move.drop?.playerId === id);
}
