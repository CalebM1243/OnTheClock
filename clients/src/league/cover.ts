import type { WaiverAdvice, WaiverMove } from "../core/api.gen";

/** The positions that may start in each lineup slot (flex slots take several). */
const SLOT_TAKES: Readonly<Record<string, readonly string[]>> = {
  QB: ["QB"],
  RB: ["RB"],
  WR: ["WR"],
  TE: ["TE"],
  K: ["K"],
  DEF: ["DEF"],
  FLEX: ["RB", "WR", "TE"],
  WRRB_FLEX: ["RB", "WR"],
  REC_FLEX: ["WR", "TE"],
  SUPER_FLEX: ["QB", "RB", "WR", "TE"],
  DL: ["DL"],
  LB: ["LB"],
  DB: ["DB"],
  IDP_FLEX: ["DL", "LB", "DB"],
};

export function slotTakes(slot: string, position: string | null): boolean {
  return position !== null && (SLOT_TAKES[slot] ?? []).includes(position);
}

function label(move: WaiverMove): string {
  const where = [move.add.position, move.add.team].filter((part) => part !== null).join(" · ");
  return where === "" ? move.add.name : `${move.add.name} (${where})`;
}

/**
 * What to say after "No one on your bench to start there" (issue #943): the first pickup
 * the Waivers tab lists whose position fits the slot, "Free now: …" when he can be added
 * now and "Put in a claim for …" when only claimed. "" when none fits, he can't be added
 * today or his game has started. Never a player the Waivers tab doesn't list.
 */
export function coverText(slot: string, advice: WaiverAdvice | null): string {
  if (advice === null) return "";
  const move = advice.moves.find((m) => slotTakes(slot, m.add.position));
  if (move === undefined || move.fromNextWeek) return "";
  if (move.addable === "now") return `Free now: ${label(move)}.`;
  if (move.addable === "claim") return `Put in a claim for ${label(move)}.`;
  return "";
}
