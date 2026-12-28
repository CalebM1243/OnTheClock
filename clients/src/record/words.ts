/** The record page's words (issue #2142). */
import type { AdviceSwapOut, AdviceTotalOut } from "../core/api.gen";

export const STARTS_EMPTY = "Starts with the next week you use Handcuff.";
/** Under this many swaps no percentage is given. */
export const ENOUGH = 20;

const VERDICTS: Record<AdviceSwapOut["verdict"], string> = {
  right: "Right",
  wrong: "Wrong",
  level: "Level",
  unknown: "No score",
};

export const verdictWord = (verdict: AdviceSwapOut["verdict"]): string => VERDICTS[verdict];

const points = (value: number): string => value.toFixed(1);
const counted = (n: number, one: string): string => `${n} ${one}${n === 1 ? "" : "s"}`;

/** "3 swaps advised, 2 right, 11.4 points gained". */
export function headline(total: AdviceTotalOut): string {
  const moved = `${points(Math.abs(total.points))} points ${total.points < 0 ? "lost" : "gained"}`;
  return `${counted(total.advised, "swap")} advised, ${total.right} right, ${moved}`;
}

/** What the headline leaves out: the wrong, level and unscored ones, and what you made. */
export function rest(total: AdviceTotalOut): string {
  const parts = [`${total.wrong} wrong`, `${total.level} level`];
  if (total.unknown > 0) parts.push(`${total.unknown} with no score`);
  return `${parts.join(", ")}. You made ${total.made} of the swaps listed.`;
}

export function howSure(total: AdviceTotalOut): string {
  const scored = total.advised - total.unknown;
  if (scored < ENOUGH) return `${counted(total.advised, "swap")} are too few to judge by.`;
  return `${Math.round((100 * total.right) / scored)}% of scored swaps were right.`;
}

export function outLine(total: AdviceTotalOut): string {
  return `Out players replaced: ${total.outReplaced}. Their replacements scored ${points(total.outPoints)}.`;
}

/** "Start A over B: 14.2 against 6.1." */
export function swapLine(swap: AdviceSwapOut): string {
  const { start, sit, startPoints, sitPoints } = swap;
  const scored = (value: number | null): string => (value === null ? "no score" : points(value));
  if (swap.out) {
    const who = sit === null ? "in an empty spot" : `for ${sit.name}, who couldn't play`;
    return `Start ${start.name} ${who}: ${scored(startPoints)}.`;
  }
  const over = sit === null ? "in an empty spot" : `over ${sit.name}`;
  return `Start ${start.name} ${over}: ${scored(startPoints)} against ${scored(sitPoints)}.`;
}

export const madeLine = (swap: AdviceSwapOut): string => (swap.made ? "You did." : "You didn't.");

export const WAITING = "Scores aren't final yet.";
export const UNREAD =
  "Scores weren't read after the games. Open this league on your computer to read them.";

export function missingLine(weeks: readonly number[]): string {
  const list = weeks.join(", ");
  return `Nothing kept for ${weeks.length === 1 ? "week" : "weeks"} ${list}.`;
}
