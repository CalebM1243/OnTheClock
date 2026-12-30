/**
 * What waiting costs at each position: the best player to expect there at one turn against
 * the best at the turn after, worked out by the server (`recommend/waiting.py`).
 *
 * Only shown: nothing here changes the advice, a value or an order.
 */
import type { PositionWait } from "./api.gen";
import { goingBy } from "./going";
import type { OddsView } from "./view";

export interface WaitRow {
  readonly position: PositionWait["position"];
  /** Whole points, as shown. */
  readonly now: number;
  readonly later: number;
  readonly drop: number;
  /** "you have 2 of 2" once the position's places are taken; else null. */
  readonly full: string | null;
  /** Whole players likely gone by the turn after; 0 when none. */
  readonly gone: number;
}

const WORDS: Readonly<Record<string, string>> = {
  QB: "Quarterback",
  RB: "Running back",
  WR: "Wide receiver",
  TE: "Tight end",
  K: "Kicker",
  DEF: "Defense",
};

/** The biggest drop first, the positions already full last. Null without the server's
 * table. */
export function waitRows(odds: OddsView): readonly WaitRow[] | null {
  if (odds.status !== "ready" || !odds.waiting?.length) return null;
  const going = new Map(goingBy(odds)?.positions.map((one) => [one.position, one.count]));
  return odds.waiting
    .map((one) => {
      const now = Math.round(one.now);
      const later = Math.round(one.later);
      const of = one.have <= one.spots ? ` of ${one.spots}` : "";
      return {
        position: one.position,
        now,
        later,
        drop: Math.max(0, now - later),
        full: one.full ? `you have ${one.have}${of}` : null,
        gone: going.get(one.position) ?? 0,
      };
    })
    .sort((a, b) => Number(a.full !== null) - Number(b.full !== null) || b.drop - a.drop);
}

/** Under this many points a drop isn't worth a sentence. */
const WORTH_SAYING = 10;

/** The line under the best pick's reasons, on the person's own turn, when one position
 * stands out: its drop is worth saying and at least twice the next one's. Else null. */
export function waitLine(odds: OddsView): string | null {
  // `showNext` is false on the person's own turn.
  if (odds.showNext) return null;
  const open = waitRows(odds)?.filter((row) => row.full === null) ?? [];
  const [first, second] = open;
  if (first === undefined || first.drop < WORTH_SAYING || first.drop < 2 * (second?.drop ?? 0))
    return null;
  const word = WORDS[first.position] ?? first.position;
  return `${word} falls off most by your next turn: ${first.drop} points.`;
}
