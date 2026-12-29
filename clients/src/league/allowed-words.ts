/** The words of "What defenses give up". It describes games played; it never calls a
 * matchup good or bad. */
import type { AllowedOut, DefenseOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";

export const POSITION_NAMES: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
  K: "Kickers",
};
export const KEY = "Stronger color gives up more points.";
export const COUNTED = "Expected points already count the opponent.";
export const TOO_EARLY = "It's too early to say. This page starts after two finished weeks.";
export const UNREAD = "This season's games can't be shown here now.";

/** "Most", "2nd most" … */
export const placeWords = (place: number): string =>
  place === 1 ? "Most" : `${ordinal(place)} most`;

export const aGame = (row: DefenseOut): string => `${row.perGame.toFixed(1)} a game`;
export const lastFour = (row: DefenseOut): string => `Last four ${row.recent.toFixed(1)}`;
export const figures = (row: DefenseOut): string =>
  `${row.perGame.toFixed(1)} a game · last four ${row.recent.toFixed(1)}`;

export const restsOn = (weeks: number): string => `From ${weeks} finished weeks.`;

export function missingWords(found: AllowedOut): string | null {
  const { missing } = found;
  if (missing.length === 0) return null;
  const list = missing.join(", ");
  return missing.length === 1
    ? `Week ${list} couldn't be read and isn't counted.`
    : `Weeks ${list} couldn't be read and aren't counted.`;
}
