import type { LineupOut, WaiverAdvice, WaiverMove } from "../core/api.gen";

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

/** The narrower flex spots by who may stand in them, as ESPN names them. */
const SEATS: Readonly<Record<string, string>> = {
  WRRB_FLEX: "RB/WR FLEX",
  REC_FLEX: "WR/TE FLEX",
};

/** A lineup slot as the pages write it: "SUPER FLEX", not Sleeper's SUPER_FLEX. */
export function seatName(slot: string): string {
  return SEATS[slot] ?? slot.replace("_", " ");
}

export function slotTakes(slot: string, position: string | null): boolean {
  return position !== null && (SLOT_TAKES[slot] ?? []).includes(position);
}

/** What a spot nobody can fill says first. */
export const NO_ONE_THERE = "No one on your bench fits.";

function label(move: WaiverMove): string {
  const where = [move.add.position, move.add.team].filter((part) => part !== null).join(" · ");
  return where === "" ? move.add.name : `${move.add.name} (${where})`;
}

/** Whether the pickup counts above 0 this week: the Waivers gain covers four weeks, so a
 * listed player can be out or on a bye now. */
function scoresThisWeek(move: WaiverMove): boolean {
  return (move.add.counted ?? move.add.projected) > 0;
}

/** One spot of the lineup, as the server answers it. */
interface Hole {
  readonly slot: string;
  readonly fix: unknown;
}

/**
 * The pickup for each hole, in order: for a spot with no fix, the next one the Waivers tab
 * lists whose position fits the slot, who counts above 0 this week, whose game hasn't started
 * and who no earlier spot was given. A player who can't be added today, or can't be told, is
 * passed over like one who scores nothing. `null` when none is left. (The phone message also
 * skips a claim: it names only who can be added now. docs/LINEUP.md.) Never a player the
 * Waivers tab doesn't list.
 */
export function coverMoves(
  holes: readonly Hole[],
  advice: WaiverAdvice | null,
): (WaiverMove | null)[] {
  const taken = new Set<string>();
  return holes.map((hole) => {
    if (hole.fix !== null || advice === null) return null;
    const move = advice.moves.find(
      (m) =>
        slotTakes(hole.slot, m.add.position) &&
        scoresThisWeek(m) &&
        !m.fromNextWeek &&
        (m.addable === "now" || m.addable === "claim") &&
        !taken.has(m.add.playerId),
    );
    if (move === undefined) return null;
    taken.add(move.add.playerId);
    return move;
  });
}

/** Whether a pickup is listed for a spot nobody on the bench fits, which the card's chance
 * to win leaves out. */
export function pickupListed(lineup: LineupOut | null, advice: WaiverAdvice | null): boolean {
  return coverMoves(lineup?.holes ?? [], advice).some((move) => move !== null);
}

/** What to say after "No one on your bench fits" for each hole (issue #943): "Free now: …"
 * when {@link coverMoves} finds one who can be added now, "Put in a claim for …" when only
 * claimed, "" for none. */
export function coverTexts(holes: readonly Hole[], advice: WaiverAdvice | null): string[] {
  return coverMoves(holes, advice).map((move) =>
    move === null
      ? ""
      : `${move.addable === "now" ? "Free now:" : "Put in a claim for"} ${label(move)}.`,
  );
}

/** One hole's text; see {@link coverTexts}. */
export function coverText(slot: string, advice: WaiverAdvice | null): string {
  return coverTexts([{ slot, fix: null }], advice)[0] ?? "";
}
