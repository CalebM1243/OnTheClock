/** The scoring page's other words. */
import type { BoardOut, LeagueFormat } from "../core/api.gen";

export const USUAL = "Your league scores like most. The usual rankings fit it.";

const LEFT_OUT: Readonly<Record<LeagueFormat["scoringLeftOut"][number], string>> = {
  receptions: "catches paid differently by position or length",
  first_downs: "first downs",
  carries: "carries",
  yardage_bonuses: "yardage bonuses",
  quarterback: "quarterback completions, attempts or sacks",
};

export const notCounted = (left: LeagueFormat["scoringLeftOut"]): string =>
  `Not counted here: ${left.map((rule) => LEFT_OUT[rule]).join(", ")}.`;

/** The Board's own notice while last season's numbers stand in. */
export function standIn(board: BoardOut): string | null {
  if (!board.standsInFor) return null;
  const why = board.unread
    ? `because ${board.standsInFor}'s couldn't be read`
    : `until ${board.standsInFor}'s are out`;
  return `These are ${board.season ?? "last"} season projections, ${why}.`;
}

export function placesText(places: number): string {
  if (places === 0) return "no change";
  const n = Math.abs(places);
  return `${n} place${n === 1 ? "" : "s"} ${places > 0 ? "higher" : "lower"}`;
}
