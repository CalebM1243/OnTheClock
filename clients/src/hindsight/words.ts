/** What the page and the shared picture say about a best possible draft. It is never
 * advice: every headline starts from "if you had known". */
import type { HindsightOut } from "../core/api.gen";
import { place } from "../rewind/load";

export const NOBODY = "Nobody could have drafted this.";

const points = (value: number): string => Math.round(value).toLocaleString("en-US");

export const headline = (best: HindsightOut): string =>
  `If you had known, you'd have finished ${place(best.place)} of ${best.teams}`;

/** "214 points ahead of the next team", or how far off the best team it still was. */
export function marginWords(best: HindsightOut): string {
  const by = points(Math.abs(best.margin));
  if (by === "0") return "level with the best team";
  return best.margin > 0 ? `${by} points ahead of the next team` : `${by} points behind the best`;
}

export const totalWords = (best: HindsightOut): string =>
  `${points(best.points)} points, with the best lineup each week`;

export const realWords = (best: HindsightOut): string =>
  `You really scored ${points(best.realPoints)} and finished ${place(best.realPlace)}.`;
