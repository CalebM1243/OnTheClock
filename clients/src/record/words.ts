/** The record page's words (issue #2142). */
import type {
  AdviceSwapOut,
  AdviceTotalOut,
  PickupGradedOut,
  PickupTotalOut,
} from "../core/api.gen";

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
  if (scored < ENOUGH)
    return `${counted(total.advised, "swap")} ${total.advised === 1 ? "is" : "are"} too few to judge by.`;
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

/** Under this many scored pickups no average is given. */
export const ENOUGH_PICKUPS = 10;
export const NO_PICKUPS = "Starts with the next pickup Handcuff advises you.";
export const NO_PICKUP_POINTS = "Open this league on your computer to score these pickups.";

export const pickupHeadline = (total: PickupTotalOut): string =>
  `${counted(total.advised, "pickup")} advised, you made ${total.made}`;

export function pickupLines(total: PickupTotalOut): readonly string[] {
  const lines: string[] = [];
  if (total.made > 0) {
    lines.push(`Those you made gave your lineup ${points(total.madePoints)} points.`);
  }
  if (total.scored > 0) {
    lines.push(`All ${total.scored} scored would have given ${points(total.allPoints)}.`);
  }
  lines.push(
    total.scored < ENOUGH_PICKUPS
      ? `${counted(total.scored, "scored pickup")}: too few to judge by.`
      : `That is ${points(total.allPoints / total.scored)} points a pickup.`,
  );
  if (total.lost > 0) lines.push(`Claimed, not won: ${total.lost}. These aren't in the points.`);
  return lines;
}

/** "Week 3: add A, drop B." */
export function pickupLine(row: PickupGradedOut): string {
  const out = row.drop === null ? "" : `, drop ${row.drop.name}`;
  return `Week ${row.week}: add ${row.add.name}${out}.`;
}

export function pickupPoints(row: PickupGradedOut): string {
  if (row.points === null) return "Not scored yet";
  const sign = row.points > 0 ? "+" : "";
  return `${sign}${points(row.points)} in ${counted(row.weeks, "week")}`;
}

export function pickupWho(row: PickupGradedOut): string {
  if (row.by === "you") return "You did.";
  if (row.lost) return "Claimed, not won.";
  if (row.by === "other") return "Someone else got him.";
  if (row.by === "nobody") return "Nobody picked him up.";
  return "Not seen on your team.";
}
